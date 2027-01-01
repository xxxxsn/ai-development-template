"""正式发布预检。默认仅核对本地文件，不依赖 Git、网络或令牌。"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile

sys.dont_write_bytecode = True
from sync_readmes import ROOT, read, require, rewrite_links, synchronize

TAG = re.compile(r'v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)', re.ASCII)
SHA = re.compile(r'[0-9a-f]{40}')
MATRIX = {'Python 3.10 · ubuntu-latest', 'Python 3.12 · ubuntu-latest',
          'Python 3.12 · windows-latest', 'Python 3.12 · macos-latest'}


def local_check(root, tag=None):
    """从源码提取常量，不导入、执行目标模板脚本。"""
    tree = ast.parse(read(root / 'scripts/upgrade.py'))
    values = [ast.literal_eval(node.value) for node in tree.body
              if isinstance(node, ast.Assign) and any(isinstance(k, ast.Name) and
                                                      k.id == 'RELEASE' for k in node.targets)]
    require(len(values) == 1 and isinstance(values[0], str), '未找到唯一 RELEASE 字符串')
    expected = 'v' + values[0]
    tag = expected if tag is None else tag
    require(TAG.fullmatch(tag) and tag == expected, '标签须为与 RELEASE 一致的 v主版本.次版本.修订号')
    title = read(root / 'README.md').splitlines()[0]
    require(title.strip() == '# AI 通用开发模板 ' + tag, 'README 标题与版本不一致')
    sections = re.split(r'^##[ \t]+', read(root / 'CHANGELOG.md'), flags=re.M)[1:]
    hits = [s for s in sections if s.startswith('[' + tag + '](')]
    require(len(hits) == 1 and hits[0] == sections[0], 'CHANGELOG 首节必须是本版本，且不得重复')
    header, _, notes = hits[0].partition('\n')
    require('/releases/tag/' + tag + ')' in header and notes.strip(), '缺少版本链接或本版发布说明')
    total = synchronize(root)
    print('本地预检通过。版本', tag, '，分发文件', total)
    return tag, notes.strip()


def context(env, publish):
    repo, sha = env.get('GITHUB_REPOSITORY', ''), env.get('GITHUB_SHA', '')
    require(env.get('GITHUB_ACTIONS') == 'true' and env.get('GITHUB_EVENT_NAME') == 'workflow_dispatch'
            and env.get('GITHUB_REF') == 'refs/heads/main', '只支持从 GitHub Actions 的 main 手动触发')
    require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repo) and SHA.fullmatch(sha),
            '仓库或提交格式错误')
    require(not publish or env.get('PUBLISH_CONFIRMED') == 'true', '本次没有勾选正式发布')
    require(env.get('GH_TOKEN') and env.get('RELEASE_TAG'), '缺少工作流凭据或版本参数')
    return repo, sha


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GitHub:
    """仅向固定的 GitHub API 主机发请求。拒绝跳转，日志不包含令牌和响应正文。"""
    def __init__(self, repo, token):
        self.repo = repo
        self.token = token
        self.opener = urllib.request.build_opener(NoRedirect())

    def call(self, path, method='GET', body=None, *, missing=False, mime=None):
        host = 'uploads.github.com' if mime else 'api.github.com'
        url = f'https://{host}/repos/{self.repo}/{path}'
        headers = {'Accept': 'application/vnd.github+json', 'Authorization': 'Bearer ' + self.token,
                   'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'ai-development-template-release'}
        if body is not None:
            headers['Content-Type'] = mime or 'application/json'
            if not mime:
                body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if missing and exc.code == 404:
                return None
            raise ValueError(f'GitHub API 返回 HTTP {exc.code}，请核对工作流权限或资源状态') from None
        except (OSError, ValueError):
            raise ValueError('GitHub API 网络异常或返回格式不符，请先检查标签、草稿和附件') from None


def main_head(api, sha):
    require(api.call('git/ref/heads/main')['object']['sha'] == sha,
            'main 已变化，请基于最新提交重新运行检查与发布')


def preflight(api, sha, tag):
    main_head(api, sha)
    require(api.call('git/ref/tags/' + tag, missing=True) is None, '标签已存在，拒绝覆盖')
    require(api.call('releases/tags/' + tag, missing=True) is None, '该版本已经发布')
    # 对同提交重新检查尚未结束或已经失败时，不能用之前一次绿灯代替。
    data = api.call('actions/workflows/check.yml/runs?branch=main&head_sha=' + sha + '&per_page=100')
    runs = [r for r in data['workflow_runs'] if r['head_sha'] == sha and r['head_branch'] == 'main'
            and r['event'] in ('push', 'workflow_dispatch') and r['head_repository']
            and r['head_repository']['full_name'].lower() == api.repo.lower()]
    require(runs, '未找到同仓库 main 目标提交的模板检查')
    run = max(runs, key=lambda r: r['id'])
    require(run['status'] == 'completed' and run['conclusion'] == 'success',
            '最新一次模板检查尚未全部通过')
    run_id = run['id']
    require(type(run_id) is int and run_id > 0, '检查批次无效')
    jobs = api.call(f'actions/runs/{run_id}/jobs?filter=latest&per_page=100')['jobs']
    for name in sorted(MATRIX):
        matches = [job for job in jobs if job['name'] == name]
        require(len(matches) == 1 and matches[0]['status'] == 'completed'
                and matches[0]['conclusion'] == 'success' and matches[0]['head_sha'] == sha,
                '指定提交缺少唯一通过的检查 ' + name)
    print('远程预检通过。main', sha, '，模板检查批次', run_id, '，四组均通过。')


def archive(root, sha, tag):
    """仅导出指定提交，无工作区临时文件、Git 历史和未跟踪文件。"""
    def git(*args):
        env = {k: v for k, v in os.environ.items() if k not in ('GH_TOKEN', 'GITHUB_TOKEN')}
        return subprocess.check_output(['git', *args], cwd=root, timeout=80, env=env)
    require(git('rev-parse', 'HEAD').decode().strip() == sha and not git('status', '--porcelain'),
            '检出提交不匹配或工作区存在变更')
    prefix = 'ai-development-template-' + tag[1:] + '/'
    raw = git('archive', '--format=zip', '--prefix=' + prefix, sha)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(z.testzip() is None, 'ZIP 完整性检查失败')
        manifest = json.loads(read(root / 'scripts/distribution.json'))
        for name in [*manifest, 'scripts/distribution.json', 'LICENSE', '.github/README.md',
                     'maintainers/release.py', 'tests/test_release.py']:
            data = z.read(prefix + name).decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
            require(data == read(root / name), 'ZIP 内容与本次检出不一致 ' + name)
    return raw


def publish(api, sha, tag, notes, raw):
    name = 'ai-development-template-' + tag + '.zip'
    digest = hashlib.sha256(raw).hexdigest()
    checksum = (digest + '  ' + name + '\n').encode('ascii')
    base = 'https://github.com/' + api.repo + '/blob/' + tag + '/'
    text = rewrite_links(notes, base) + '\n\n## 完整母版与校验\n\n'
    text += f'下载附件 {name}。对应 SHA-256 为 \n\n    {digest}\n\n'
    text += '请使用同名 .sha256 文件校验此附件。GitHub 自动生成的源码压缩包有独立的打包方式。'
    main_head(api, sha)
    # 先独占新标签。并发调用或已存在的标签会让 GitHub 拒绝创建，绝不更新引用。
    ref = api.call('git/refs', 'POST', {'ref': 'refs/tags/' + tag, 'sha': sha})
    require(ref['object']['sha'] == sha, '新标签与目标提交不一致')
    print('已创建标签', tag, flush=True)
    draft = api.call('releases', 'POST', {'tag_name': tag, 'target_commitish': sha, 'draft': True,
                     'prerelease': False, 'name': 'AI 通用开发模板 ' + tag, 'body': text})
    rid = draft['id']
    require(type(rid) is int and rid > 0 and draft['draft'] and draft['tag_name'] == tag,
            '返回的发布草稿不符合预期')
    path = f'releases/{rid}'
    print('已创建发布草稿', rid, flush=True)
    for filename, payload, mime in [(name, raw, 'application/zip'),
                                    (name + '.sha256', checksum, 'text/plain')]:
        result = api.call(path + '/assets?name=' + filename, 'POST', payload, mime=mime)
        require(result['name'] == filename and result['size'] == len(payload)
                and result['state'] == 'uploaded', '上传附件不完整 ' + filename)
        if result.get('digest'):
            require(result['digest'] == 'sha256:' + hashlib.sha256(payload).hexdigest(),
                    '附件摘要不一致 ' + filename)
    main_head(api, sha)
    require(api.call('git/ref/tags/' + tag)['object']['sha'] == sha, '发布前标签已变化')
    result = api.call(path, 'PATCH', {'draft': False, 'prerelease': False, 'make_latest': 'true'})
    require(not result['draft'] and not result['prerelease'] and result['tag_name'] == tag,
            '请在 Releases 核实发布状态')
    print('已正式发布 https://github.com/' + api.repo + '/releases/tag/' + tag)
    print('SHA-256', digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='仅本机检查，默认行为')
    mode.add_argument('--remote', action='store_true', help='手动工作流预检，不创建标签或 Release')
    mode.add_argument('--publish', action='store_true', help='仅手动发布工作流的写入步骤可用')
    args = parser.parse_args()
    if not (args.remote or args.publish):
        local_check(ROOT)
        return
    repo, sha = context(os.environ, args.publish)
    tag, notes = local_check(ROOT, os.environ['RELEASE_TAG'])
    api = GitHub(repo, os.environ['GH_TOKEN'])
    preflight(api, sha, tag)
    raw = archive(ROOT, sha, tag)
    print('已核对 ZIP，字节数', len(raw))
    if args.publish:
        publish(api, sha, tag, notes, raw)
    else:
        print('预检结束，未创建标签或 Release。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, SyntaxError, subprocess.SubprocessError, zipfile.BadZipFile,
            KeyError, IndexError, TypeError, ValueError) as exc:
        sys.exit('发布流程停止。' + str(exc))
