"""换机体检。默认只读本地，显式 --remote 才查询上游，永不提交、拉取或安装。"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path
from kit import (BOARD, COLUMNS, FOCUS, HANDOFF, HEAD, REG, REGISTER, ROOT, TRACE,
                 dump, linklike, load, pairs, read, safe, split, table)

# 工具版本从业务目录之外的受信 PATH 获取。不能借版本检查运行项目包装器。
TOOLS = {
    'git': ('--version',), 'node': ('--version',), 'java': ('-version',),
    'javac': ('-version',), 'docker': ('--version',), 'go': ('version',),
    'rustc': ('--version',),
}
LOCKS = set(('package-lock.json npm-shrinkwrap.json pnpm-lock.yaml yarn.lock bun.lock '
             'bun.lockb poetry.lock pipfile.lock uv.lock pdm.lock go.sum cargo.lock '
             'composer.lock gemfile.lock gradle.lockfile packages.lock.json pubspec.lock').split())
MANIFESTS = LOCKS | set(('package.json pyproject.toml requirements.txt setup.cfg setup.py '
                          'pipfile pom.xml build.gradle build.gradle.kts settings.gradle '
                          'settings.gradle.kts gradle-wrapper.properties maven-wrapper.properties '
                          'go.mod cargo.toml composer.json gemfile pubspec.yaml dockerfile '
                          'compose.yaml compose.yml docker-compose.yaml docker-compose.yml '
                          '.nvmrc .node-version .python-version .java-version .tool-versions '
                          'global.json .env.example').split())
SKIP = set(('.git .hg .svn .idea .venv venv node_modules __pycache__ .pytest_cache '
            '.mypy_cache .tox .gradle .next target dist .cache .pnpm-store .ai-template').split())
CODE = set('py pyw java kt kts swift dart js jsx ts tsx mjs cjs vue svelte go rs rb php sh bat ps1 cs cpp c h sql html css scala'.split())
SHA = re.compile(r'(?:[a-f0-9]{40}|[a-f0-9]{64})')
SECRET = re.compile(r'(?i)(?:https?:|@|://|(?:gh[pousr]|github_pat|glpat|sk|xox[baprs])[-_]|(?:password|passwd|token|secret|api[._-]?key)[=:_-]|[a-z0-9_-]{40,}|[\x00-\x1f\x7f])')
ENVLINE = re.compile(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]{0,127})\s*=\s*(.*)$')


def show(value):
    """仅展示普通标签和相对文件名，不回显 URL、凭据形态或控制字符。"""
    if not value:
        return None
    if SECRET.search(value) or value.startswith(('/', '\\')) or len(value) > 200:
        return '〈隐藏〉'
    return value


def executable(name, project):
    path = shutil.which(name)
    if not path:
        return None
    p = Path(path).absolute()
    if p.is_relative_to(project) or p.resolve().is_relative_to(project):
        return None
    if os.name == 'nt' and p.suffix.lower() != '.exe':
        return None
    return str(p)


def run(cmd, cwd, env, seconds=6):
    try:
        result = subprocess.run(cmd, shell=False, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=seconds)
        return result.returncode, result.stdout.decode('utf-8', 'replace'), result.stderr.decode('utf-8', 'replace')
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return -1, '', ''


def versions(project, wanted, warnings):
    out = {'python': platform.python_version()}
    # 防止启动参数注入，也不加载 npm、Maven、Gradle 或 Corepack 项目插件。
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ('PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TMP', 'TEMP', 'JAVA_HOME')}
    env.update(LC_ALL='C', GOTOOLCHAIN='local', GOWORK='off', RUSTUP_AUTO_INSTALL='0')
    for name in sorted(wanted):
        path = executable(name, project)
        version = None
        if path:
            code, stdout, stderr = run([path, *TOOLS[name]], Path(path).parent, env)
            match = re.search(r'(?<![\d.])\d{1,5}(?:\.\d{1,5}){1,3}(?![\d.])', stdout + '\n' + stderr)
            if code == 0 and match:
                version = match.group()
        out[name] = version
        if not version:
            warnings.append(name + ' 不可用或版本未知，请核对 PATH 与对应开发环境')
    return out


def env_keys(file, require_value):
    if linklike(file) or not file.is_file():
        return set()
    if file.stat().st_size > 1024 * 1024:
        raise ValueError()
    keys = set()
    for line in file.read_text(encoding='utf-8-sig').splitlines():
        m = ENVLINE.fullmatch(line)
        if not m:
            continue
        name, raw = m.groups()
        if not require_value or (raw.strip() not in ('', "''", '""') and not raw.startswith('#')):
            keys.add(name)
    return keys


# 设计目录收纳通用流程的版本记录。正式审批和设计登记可分别启用。
PRODUCT_INDEXES = ('ai/product.json', 'ai/design.json')
PRODUCT_DIRS = ('docs/00-project/product', 'docs/00-project/design', 'docs/03-prototype')


def env_path(name):
    return name.lower() == '.env' or name.lower().startswith('.env.')


def product_file(rel):
    return (rel in PRODUCT_INDEXES or any(rel.startswith(d + '/') for d in PRODUCT_DIRS)) and not env_path(rel.split('/')[-1])


def product_inventory(root, required, warnings, errors):
    """仅输出一个汇总值。普通原型、审核材料、历史和用户登记的外部位置一起核对。"""
    files = set()
    complete = True

    immutable = {}

    def need(rel):
        path = safe(root, rel)
        if env_path(path.name):
            raise ValueError()
        files.add(path)
        required.add(path)

    try:
        for index in PRODUCT_INDEXES:
            if safe(root, index).exists():
                need(index)
        if root / 'ai/design.json' in files or safe(root, 'docs/00-project/design').exists():
            from design import evidence_paths, immutable_files
            immutable = immutable_files(root)
            for rel in evidence_paths(root):
                need(rel)
    except (ValueError, TypeError, OSError, KeyError, ImportError, RecursionError):
        errors.append('设计索引或登记路径无法核查，请检查 ai/design.json、ai/product.json 与原件')
        complete = False

    # 独立遍历，避免业务扫描的跳过规则漏掉 dist 等目录中的演示稿。
    # 历史目录也参与检查，审核原件不会进入终端或快照。
    def fail(exc):
        raise exc

    for name in PRODUCT_DIRS:
        try:
            base = safe(root, name)
            if not base.exists():
                continue
            if not base.is_dir():
                raise ValueError()
            for folder, children, names in os.walk(base, onerror=fail, followlinks=False):
                parent = Path(folder)
                if '.git' in children or '.git' in names or any(linklike(parent / c) for c in children):
                    raise ValueError()
                if (name == 'docs/00-project/product' and parent.parent == base
                        and re.fullmatch('v[0-9]+', parent.name)):
                    for part in ('plan.json', 'prototype.html', 'REVIEW.md'):
                        need((parent / part).relative_to(root).as_posix())
                for fn in names:
                    if env_path(fn):
                        continue
                    need((parent / fn).relative_to(root).as_posix())
        except (ValueError, OSError):
            complete = False
            errors.append(name + ' 含不可读内容、链接或嵌套仓库，无法完整核对产品资料')

    from product import summary
    review = summary(root)
    if review['status'] in ('invalid', 'stale'):
        complete = False
        errors.append('产品审核记录不完整或已变化，请运行 product status 并核对原件')
    if (review.get('pending') or {}).get('status') in ('invalid', 'stale'):
        complete = False
        warnings.append('待审版本发生变更，先核对 product diff 和送审材料再迁移')

    total = 0
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda f: f.relative_to(root).as_posix()):
        try:
            rel = path.relative_to(root).as_posix()
            item = safe(root, rel)
            if not item.is_file() or item.stat().st_nlink != 1:
                raise ValueError()
            size = item.stat().st_size
            total += size
            if size > 16 * 1024 * 1024 or total > 256 * 1024 * 1024:
                raise ValueError()
            with item.open('rb') as f:
                data = f.read(size + 1)
            if len(data) != size:
                raise ValueError()
            if path.suffix.lower() in ('.json', '.html', '.htm', '.md', '.txt', '.yaml', '.yml'):
                data = data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').encode()
            fingerprint = hashlib.sha256(data)
            if rel in immutable and fingerprint.hexdigest() != immutable[rel]:
                errors.append('历史原型或归档报告与登记的内容不符，请核对 ' + show(rel))
                complete = False
            digest.update(rel.encode() + b'\0' + fingerprint.digest())
        except (OSError, ValueError):
            complete = False
            errors.append('产品资料缺失、不可读、含链接、过大或读取时有变化，请核对 ' + show(rel))
    return len(files), digest.hexdigest() if complete else None


def inventory(project, root, warnings, errors):
    """不读取业务源代码示例的内容。锁文件与依赖声明仅作本机汇总指纹。"""
    required = {root / k for k in ('AGENTS.md', 'CLAUDE.md', 'project.yaml', BOARD, FOCUS, HANDOFF, TRACE, REGISTER)}
    try:
        standards = set(load(root)['technology']['standards'])
        for row in table(read(root, BOARD), HEAD):
            if row[7].startswith('ai/sessions/'):
                required.add(safe(root, row[7]))
        for row in table(read(root, REGISTER), REG):
            required.add(safe(root, row[2]))
        for row in table(read(root, TRACE), COLUMNS):
            for file in split(row[3]) + split(row[7]):
                required.add(safe(root, file))
        for file in re.findall(r'^最近记录：(ai/sessions/[^\r\n]+\.md)$', read(root, HANDOFF), re.M):
            required.add(safe(root, file))
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        standards = set()
        errors.append('项目配置或追踪记录无法完整读取，请先运行 check-project 检查')
    product_count, product_hash = product_inventory(root, required, warnings, errors)
    wanted = {'git'}
    if standards.intersection({'java', 'spring-boot', 'mybatis-plus', 'android'}):
        wanted.update(('java', 'javac'))
    if standards.intersection({'vue3', 'react'}):
        wanted.add('node')
    if 'docker' in standards:
        wanted.add('docker')

    manifests, missing_env, gaps = [], set(), []
    critical = set(required)
    # 初始化后才有升级基线。质量策略和现场按需创建，空白项目不强求。
    for key in ('.ai-template/baseline.json', 'ai/quality.json', 'ai/team.json', 'ai/trace.json'):
        try:
            optional = safe(root, key)
            if optional.is_file():
                critical.add(optional)
        except (OSError, ValueError):
            gaps.append(True)
    def walk_error(_):
        gaps.append(True)

    for directory, subdirs, files in os.walk(project, onerror=walk_error, followlinks=False):
        parent = Path(directory)
        if parent != project and ('.git' in subdirs or '.git' in files):
            subdirs[:] = []
            gaps.append(True)
            continue
        subdirs[:] = sorted(x for x in subdirs if x.lower() not in SKIP and not linklike(parent / x))
        for name in sorted(files):
            path = parent / name
            if name == '.ai-kit.lock' or linklike(path) or not path.is_file():
                continue
            file = name.lower()
            if file in MANIFESTS or file.endswith('.lock'):
                manifests.append(path)
                if file in ('pom.xml', 'build.gradle', 'build.gradle.kts', 'gradle-wrapper.properties'):
                    wanted.update(('java', 'javac'))
                if file in ('package.json', 'package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml',
                            'yarn.lock', 'bun.lock', 'bun.lockb', '.nvmrc', '.node-version'):
                    wanted.add('node')
                if file in ('dockerfile', 'compose.yaml', 'compose.yml', 'docker-compose.yml', 'docker-compose.yaml'):
                    wanted.add('docker')
                if file == 'go.mod':
                    wanted.add('go')
                if file == 'cargo.toml':
                    wanted.add('rustc')
                if file == '.env.example':
                    try:
                        required_keys = env_keys(path, False)
                        local = env_keys(parent / '.env', True)
                        missing_env.update(k for k in required_keys - local if not os.environ.get(k, '').strip())
                    except (ValueError, OSError):
                        gaps.append(True)
            if (file in MANIFESTS or file.endswith('.lock') or file.rsplit('.', 1)[-1] in CODE
                    or (file.endswith('.md') and path.is_relative_to(root / 'ai')
                        and not path.is_relative_to(root / 'ai/archive'))):
                critical.add(path)

    digest = hashlib.sha256()
    for path in manifests:
        if path.name.lower() == '.env.example':
            continue
        digest.update(path.relative_to(project).as_posix().encode('utf-8', 'replace') + b'\0')
        try:
            if path.stat().st_size > 16 * 1024 * 1024:
                raise ValueError()
            data = path.read_bytes()
            if path.name.lower() != 'bun.lockb':
                data = data.replace(b'\r\n', b'\n')
            digest.update(hashlib.sha256(data).digest())
        except (ValueError, OSError):
            gaps.append(True)
    for folder in {f.parent for f in manifests if f.name.lower() == 'package.json'}:
        if not any(f.name.lower() in {'package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml',
                                     'yarn.lock', 'bun.lock', 'bun.lockb'}
                   and folder.is_relative_to(f.parent) for f in manifests):
            warnings.append('检测到 package.json，但当前目录及项目内上级未发现锁文件，请核对依赖固定方式')
            break
    if gaps:
        warnings.append('存在嵌套仓库、不可读目录或超限文件，部分检查未知')
    if missing_env:
        warnings.append('环境样例声明的变量未发现非空值，按实际项目核对是否需要补齐')
    if sys.version_info < (3, 10):
        errors.append('运行此工具需要 Python 3.10 或更高版本')
    inventory_data = {
        'system': platform.system(), 'architecture': platform.machine(),
        'tools': versions(project, wanted, warnings),
        'manifests': [show(f.relative_to(project).as_posix()) for f in manifests],
        'manifest_hash': digest.hexdigest() if not gaps else None,
        'missing_env': sorted(k for k in missing_env if not re.search(r'(?i)(?:^ghp_|^github_pat_|^sk_|[a-z0-9]{40,})', k)),
        'sidecar': root != project,
        'product_count': product_count, 'product_hash': product_hash,
    }
    missing = [p for p in required if not p.is_file() or linklike(p)]
    if missing:
        errors.append('协作记录引用的文件缺失或为链接，请检查交接、证据及实现路径')
    return inventory_data, critical, missing


def git_report(project, critical, absent, expect, remote, warnings, errors):
    info = dict(branch=None, head=None, upstream=None, ahead=None, behind=None, state='unknown',
                dirty=None, staged=None, unstaged=None, untracked=None, conflicts=None,
                missing=[], expected='unknown' if expect else 'not_requested',
                remote='unknown' if remote else 'not_requested', remote_head=None)
    git = executable('git', project)
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith('GIT_') or k.upper() == 'GIT_CONFIG_NOSYSTEM'}
    if os.environ.get('GIT_CONFIG_GLOBAL') == os.devnull:
        env['GIT_CONFIG_GLOBAL'] = os.devnull
    env.update(GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0', LC_ALL='C',
               GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_PAGER='cat')
    opts = ['-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false',
            '-c', 'core.hooksPath=' + os.devnull, '-c', 'core.quotePath=false']

    def call(*args, online=False):
        e = env.copy()
        if online:
            e.update(GIT_ALLOW_PROTOCOL='file:https:http:ssh:git', GIT_SSH_COMMAND='ssh -o BatchMode=yes')
        return run([git, *opts, *args], project, e, 20 if online else 10)[:2]

    def get(*args):
        rc, out = call(*args)
        return out.rstrip('\n\r') if rc == 0 else ''

    def flag(p, why):
        info['missing'].append({'path': show(p.relative_to(project).as_posix()), 'reason': why})

    for p in sorted(absent):
        flag(p, '引用缺失或路径不安全')
    if not git or not (project / '.git').exists():
        info['state'] = 'no_repository' if git else 'unknown'
        warnings.append('业务目录没有独立 Git 仓库或无法使用 Git，版本、提交和远端同步情况未知')
        if expect or remote:
            errors.append('无法核实指定提交或远端')
        return info
    top = get('rev-parse', '--show-toplevel')
    if not top or Path(top).resolve() != project:
        errors.append('Git 根目录无法确认，未检查外层仓库')
        return info
    branch = get('symbolic-ref', '--quiet', '--short', 'HEAD')
    head = get('rev-parse', '--verify', 'HEAD^{commit}')
    info.update(branch=show(branch), head=head if SHA.fullmatch(head) else None)
    if not head:
        info['state'] = 'unborn'
        warnings.append('本地尚无有效提交，换机前需建立可核对的版本')
    if not branch:
        warnings.append('当前没有可辨识的分支，可能处于分离 HEAD 状态')
    if expect:
        commit = get('rev-parse', '--verify', expect + '^{commit}')
        if not SHA.fullmatch(commit) or not commit.startswith(expect.lower()):
            commit = ''
        if commit and commit == head:
            info['expected'] = 'exact'
        elif commit and head and call('merge-base', '--is-ancestor', commit, head)[0] == 0:
            info['expected'] = 'ancestor'
        else:
            info['expected'] = 'missing_or_unknown'
            errors.append('HEAD 未能证明包含指定提交，请核对分支、浅克隆和旧机未同步工作')
    if get('rev-parse', '--is-shallow-repository') == 'true':
        warnings.append('浅克隆的历史不完整，提交包含关系可能无法确认')
    upstream = get('rev-parse', '--abbrev-ref', '--symbolic-full-name', '@{upstream}')
    info['upstream'] = show(upstream)
    if head and upstream:
        nums = get('rev-list', '--left-right', '--count', 'HEAD...@{upstream}').split()
        if len(nums) == 2 and all(n.isdigit() for n in nums):
            a, b = map(int, nums)
            info.update(ahead=a, behind=b,
                        state='diverged' if a and b else 'ahead' if a else 'behind' if b else 'equal')
            if a or b:
                warnings.append('HEAD 与本地上游快照不同，请核对未推送、落后或分叉情况')
        else:
            warnings.append('本地上游差异无法计算')
    elif head:
        info['state'] = 'no_upstream'
        warnings.append('未找到可比较的本地上游引用，无法断定代码已同步')
    if remote:
        # 只查当前分支配置的上游，不猜 origin 或 main，不输出远端 URL 与错误原文。
        name = get('config', '--get', f'branch.{branch}.remote') if branch else ''
        ref = get('config', '--get', f'branch.{branch}.merge') if branch else ''
        if name in get('remote').splitlines() and re.fullmatch('[A-Za-z0-9_.][A-Za-z0-9_.-]*', name) and ref.startswith('refs/heads/'):
            rc, out = call('ls-remote', '--refs', '--exit-code', name, ref, online=True)
            hashes = [x.split('\t')[0] for x in out.splitlines() if x.endswith('\t'+ref)]
            if rc == 0 and len(hashes) == 1 and SHA.fullmatch(hashes[0]):
                rh = hashes[0]
                info.update(remote_head=rh, remote='equal' if rh == head else 'different')
                if rh != head:
                    warnings.append('实时上游分支头与本机 HEAD 不同；本地领先落后数可能已经过期')
        if info['remote'] == 'unknown':
            errors.append('未能查询实时上游，检查受信远端、分支配置、凭据或网络')

    # Git 属性允许自定义清洗进程。先禁用后检查，不启动项目声明的过滤器。
    rc, filters = call('config', '--name-only', '--get-regexp', r'^filter\..*\.(clean|process|required)$')
    if rc not in (0, 1) or any(not re.fullmatch(r'filter\.[\w./-]+\.(clean|process|required)', k) for k in filters.splitlines()):
        errors.append('无法安全确认 Git 过滤器，工作区状态未知')
        return info
    for k in filters.splitlines():
        opts.extend(['-c', k + ('=false' if k.endswith('.required') else '=')])
    rc, out = call('status', '--porcelain=v1', '-z', '--no-renames', '--untracked-files=all', '--ignore-submodules=all')
    if rc:
        errors.append('无法读取工作区状态，不能断言文件均已同步')
        return info
    records = {item[3:]: item[:2] for item in out.split('\0') if len(item) >= 4}
    conflict = {'DD', 'AU', 'UD', 'UA', 'DU', 'AA', 'UU'}
    states = records.values()
    info.update(dirty=bool(records), staged=sum(x[0] not in ' ?' and x not in conflict for x in states),
                unstaged=sum(x[1] not in ' ?' and x not in conflict for x in states),
                untracked=sum(x == '??' for x in states), conflicts=sum(x in conflict for x in states))
    if records:
        warnings.append('存在未提交、冲突或未跟踪的本地变更，换机可能遗漏')
    if info['conflicts']:
        errors.append('存在未解决的 Git 合并冲突')
    rc, tree = call('ls-tree', '-r', '--name-only', '-z', 'HEAD') if head else (0, '')
    if rc:
        errors.append('无法读取 HEAD 文件树，关键文件是否在提交中未知')
        return info
    committed = set(tree.split('\0'))
    # 稀疏检出或某些索引标记会使 Git 工作区看似干净，单独核对 HEAD 中的产品文件。
    for name in sorted(k for k in committed if product_file(k.removeprefix('.ai-kit/'))):
        if project / name in absent:
            continue
        path = project / name
        try:
            present = safe(project, name).is_file()
        except (ValueError, OSError):
            present = False
        if not present:
            critical.discard(path)
            flag(path, 'HEAD 中的产品资料在本机缺失或为链接')
            errors.append('产品文件缺失，请核对删除、稀疏检出和当前版本 ' + show(name))
    # 文件被删时 os.walk 看不到它。结合索引和 HEAD 找回删除的关键路径。
    for name, status in records.items():
        if 'D' not in status or name not in committed or product_file(name.removeprefix('.ai-kit/')):
            continue
        p = project / name
        file = p.name.lower()
        if (file in MANIFESTS or file.endswith('.lock') or file.rsplit('.', 1)[-1] in CODE
                or name.endswith(('ai/quality.json', '.ai-template/baseline.json', '/RESUME.md'))
                or ('ai/sessions/' in name and file.endswith('.md'))):
            critical.add(p)
    for path in sorted(critical.difference(absent)):
        rel = path.relative_to(project).as_posix()
        if rel in records:
            flag(path, '未跟踪' if records[rel] == '??' else '本地有改动 ' + records[rel])
        elif rel not in committed:
            flag(path, '被忽略或未纳入 HEAD')
    if info['missing']:
        warnings.append('有关键文件缺失、被忽略或本地版本不在 HEAD，请逐项核对，切勿批量加入私有文件')
    return info


def snapshot(report):
    env = report['environment']
    return {'schema': 2, 'head': report['git']['head'], 'product_hash': env['product_hash'],
            **{key: env[key] for key in ('system', 'architecture', 'tools', 'manifest_hash')}}


def compare(file, current, warnings, errors):
    if linklike(file) or not file.is_file() or file.stat().st_size > 65536:
        raise ValueError()
    old = json.loads(file.read_text(encoding='utf-8-sig'), object_pairs_hook=pairs)
    if not isinstance(old, dict) or type(old.get('schema')) is not int or old['schema'] not in (1, 2):
        raise ValueError()
    legacy = old['schema'] == 1
    if (old.keys() != (current.keys() - {'product_hash'} if legacy else current.keys())
            or old.get('product_hash') is not None and (not isinstance(old['product_hash'], str)
                or not re.fullmatch('[a-f0-9]{64}', old['product_hash']))
            or not isinstance(old['tools'], dict) or not set(old['tools']) <= {'python', *TOOLS}
            or not {'python', 'git'} <= set(old['tools'])
            or any(not isinstance(old[k], str) for k in ('system', 'architecture'))
            or any(x is not None and not isinstance(x, str)
                   for x in (old['head'], old['manifest_hash'], *old['tools'].values()))
            or old['head'] is not None and not SHA.fullmatch(str(old['head']))
            or old['manifest_hash'] is not None and not re.fullmatch('[a-f0-9]{64}', str(old['manifest_hash']))
            or any(x is not None and not re.fullmatch(r'\d{1,5}(?:\.\d{1,5}){1,3}', str(x))
                   for x in old['tools'].values())):
        raise ValueError()
    # 不回显外部快照的自由文本，避免把其中的私密数据当成消息转发。
    fields = [k for k in ('system', 'architecture', 'head', 'manifest_hash') if old[k] != current[k]]
    different = [k for k in sorted(old['tools'].keys() | current['tools'].keys())
                 if old['tools'].get(k, '-') != current['tools'].get(k, '-')]
    if fields or different:
        warnings.append('与旧机快照存在差异；版本变化不一定是故障，请核对并复跑测试')
    if legacy:
        warnings.append('旧快照没有产品资料指纹，请在旧机更新工具重新导出或另行核对完整原件')
    elif not old['product_hash'] or old['product_hash'] != current['product_hash']:
        fields.append('product_hash')
        errors.append('两机产品资料不一致或完整性未知，请核对审核索引、原型、文档、报告和版本记录，暂不续接')
    if not old['head'] or not old['manifest_hash'] or not all(old['tools'].values()):
        warnings.append('旧机快照有未知值，不能证明两机环境一致')
    return {'different_fields': fields, 'different_tools': different}


LABELS = {'unknown': '未知', 'no_repository': '未建独立仓库', 'unborn': '尚无提交',
          'no_upstream': '无本地上游', 'equal': '一致', 'ahead': '领先', 'behind': '落后',
          'diverged': '已分叉', 'different': '不一致', 'exact': '与 HEAD 相同',
          'ancestor': '已包含于 HEAD', 'missing_or_unknown': '缺失或未知',
          'not_requested': '未指定或未查询'}


def human(result):
    g, e = result['git'], result['environment']
    def val(k):
        return g[k] if g[k] is not None else '未知'
    print('协作目录：' + ('.ai-kit' if e['sidecar'] else '业务根目录'))
    print('分支：%s   HEAD：%s   上游：%s' % (val('branch'), val('head'), val('upstream')))
    print('本地上游快照：%s（领先 %s，落后 %s）' % (LABELS[g['state']], val('ahead'), val('behind')))
    print('指定提交：%s   实时远端：%s' % (LABELS[g['expected']], LABELS[g['remote']]))
    print('已暂存 %s，未暂存 %s，未跟踪 %s，冲突 %s' %
          tuple(val(k) for k in ('staged', 'unstaged', 'untracked', 'conflicts')))
    for row in g['missing'][:20]:
        print('关键文件：%s · %s' % (row['path'], row['reason']))
    if len(g['missing']) > 20:
        print('更多关键文件请使用 --json 检查')
    print('产品资料核查 %d 项 · %s' % (e['product_count'], '已计算汇总指纹' if e['product_hash'] else '完整性未知'))
    print('工具版本：' + '，'.join(k + ' ' + (v or '未知') for k, v in e['tools'].items()))
    print('发现清单：' + ('，'.join(e['manifests'][:20]) or '未发现常用依赖清单'))
    if e['missing_env']:
        print('待核对变量名：' + '，'.join(e['missing_env']))
    if result['comparison'] is not None:
        c = result['comparison']
        print('快照差异：' + ('，'.join(c['different_fields'] + c['different_tools']) or '已比较字段无差异'))
    for k, title in [('errors', '错误'), ('warnings', '提醒')]:
        for message in result[k]:
            print(title + '：' + message)
    print('体检结束；没有执行项目测试，未提交或同步。')


class DoctorParser(argparse.ArgumentParser):
    def error(self, message):
        # 参数有可能误含凭据或绝对路径，不回显原文。
        tip = '参数无效，请使用 doctor --help 查看可用选项'
        if '--json' in sys.argv:
            print(dump({'status': 'error', 'errors': [tip], 'warnings': []}))
        else:
            self.print_usage(sys.stderr)
            print(tip, file=sys.stderr)
        self.exit(2)


def main():
    parser = DoctorParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--root', type=Path, default=ROOT, help='协作根或其直接业务根')
    parser.add_argument('--json', action='store_true', help='输出结构化结果')
    parser.add_argument('--strict', action='store_true', help='提醒也返回 1')
    parser.add_argument('--expect', help='旧机提交号（7至40位或64位十六进制）')
    parser.add_argument('--remote', action='store_true', help='仅向可信上游执行 git ls-remote')
    parser.add_argument('--export', type=Path, help='在工程外新建环境快照文件，拒绝覆盖')
    parser.add_argument('--compare', type=Path, help='核对旧机导出的快照')
    args = parser.parse_args()
    try:
        if args.expect is not None and not re.fullmatch(r'(?:[a-fA-F0-9]{7,40}|[a-fA-F0-9]{64})', args.expect):
            raise ValueError()
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError()
        side = root / '.ai-kit'
        if root.name != '.ai-kit' and not linklike(side) and (side / 'project.yaml').is_file():
            if (root / BOARD).is_file():
                raise ValueError()
            root = side
        project = root.parent if root.name == '.ai-kit' else root
        if not (root / 'project.yaml').is_file():
            raise ValueError()
        warnings, errors = [], []
        env, critical, absent = inventory(project, root, warnings, errors)
        git = git_report(project, critical, absent, args.expect, args.remote, warnings, errors)
        result = {'git': git, 'environment': env, 'comparison': None,
                  'warnings': warnings, 'errors': errors}
        current = snapshot(result)
        if args.compare:
            result['comparison'] = compare(args.compare, current, warnings, errors)
        if args.export:
            if (args.export.resolve().is_relative_to(project) or args.export.exists()
                    or linklike(args.export) or args.export.suffix.lower() != '.json'):
                raise ValueError()
            with args.export.open('x', encoding='utf-8', newline='\n') as f:
                f.write(dump(current) + '\n')
        result['status'] = 'error' if errors else 'warn' if warnings else 'ok'
        if args.json:
            print(dump(result))
        else:
            human(result)
        return int(bool(errors or (warnings and args.strict)))
    except (OSError, ValueError, TypeError, RuntimeError, RecursionError):
        msg = '无法完成，请检查协作根、提交号、快照格式、读取权限和新建目标（工程外未占用的 .json 文件）'
        print(dump({'status': 'error', 'errors': [msg], 'warnings': []}) if args.json else msg)
        return 2


if __name__ == '__main__':
    sys.exit(main())
