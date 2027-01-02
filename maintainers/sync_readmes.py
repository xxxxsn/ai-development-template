"""核对根 README、GitHub 镜像和发行清单。仅 --apply 写入，--refresh 要求先审查路径。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
MIRROR = '.github/README.md'
MANIFEST = 'scripts/distribution.json'
LINK = re.compile(r'\]\(([^)]+)\)')
FIRST = {'.editorconfig', '.env.example', '.gitignore', 'AGENTS.md', 'CHANGELOG.md',
         'CLAUDE.md', 'README.md', 'aikit.py', 'project.yaml', '协作手册.md', '验证说明.md'}
# 维护文档、测试、真实会话和工作资料都不能自动进入业务副本。
AI = {'ai/' + name + '.md' for name in (
    'ASSUMPTIONS CURRENT_STATUS DECISIONS DEVELOPMENT_PLAN DO_NOT_CHANGE HANDOFF '
    'KNOWN_ISSUES MEMORY NEXT_STEPS PROGRESS PROJECT_CONTEXT TASK_BOARD archive/README '
    'sessions/README').split()}
DOCS = {'docs/' + name + '/README.md' for name in (
    '00-project 01-product 02-features 03-prototype 04-ui-design 05-architecture '
    '06-database 07-api 08-business 09-integration 10-testing 11-deployment '
    '12-security 13-decisions').split()}
DOCS.update({'docs/00-project/ARTIFACTS.md', 'docs/00-project/TRACEABILITY.md',
             'docs/10-testing/启动验收.md'})
TYPES = {'examples': {'.yaml', '.md'}, 'scripts': {'.py', '.md', '.json'},
         **{key: {'.md'} for key in ('prompts', 'rules', 'standards', 'templates')}}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(file):
    require(file.is_file() and not file.is_symlink(), '缺少普通文件 ' + file.name)
    # 与初始化器保持一致。Windows 的文本换行不会改变规范化摘要。
    return file.read_text(encoding='utf-8-sig')


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def local(dest):
    return not (dest.startswith(('#', '/')) or urlsplit(dest).scheme)


def rewrite_links(text, prefix):
    def convert(match):
        dest = match[1]
        return '](' + (prefix if local(dest) else '') + dest + ')'
    return LINK.sub(convert, text)


def check_links(root, text):
    for target in LINK.findall(text):
        if not local(target):
            continue
        path = (root / unquote(urlsplit(target).path)).resolve()
        require(path.is_relative_to(root.resolve()) and path.exists(),
                'README 相对链接不存在或越界 ' + target)


def expected(root):
    # 仅分发经过审查的面板模板片段，不收录任何业务原型、浏览器导出或本地快照。
    names = FIRST | AI | DOCS | {'scripts/dashboard.html', 'scripts/prompt_center.html',
                                 'scripts/product_panel.html', 'scripts/product_prompts.py', 'scripts/LICENSE.md'}
    for folder, suffixes in TYPES.items():
        base = root / folder
        require(base.is_dir() and not base.is_symlink(), '缺少模板目录 ' + folder)
        for file in base.rglob('*'):
            name = file.relative_to(root).as_posix()
            require(not file.is_symlink(), '拒绝模板链接 ' + name)
            if not file.is_file() or file.suffix not in suffixes or name == MANIFEST:
                continue
            require(not any(p.startswith('.') or p == '__pycache__' for p in Path(name).parts),
                    '请先移除模板目录内隐藏文件或缓存 ' + name)
            names.add(name)
    require(len(names) == len({x.casefold() for x in names}), '发行路径有大小写冲突')
    out = {}
    for name in sorted(names):
        file = root / name
        require(file.resolve() == root.resolve() / name, '发行路径包含链接 ' + name)
        out[name] = digest(read(file))
    return out


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, '发行清单含重复键 ' + key)
        result[key] = value
    return result


def replace(file, content):
    require(file.resolve() == file and not file.is_symlink(), '拒绝写入链接目标')
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        tmp.write_bytes(content.encode('utf-8'))
        if file.exists():
            tmp.chmod(file.stat().st_mode & 0o777)
        os.replace(tmp, file)
    finally:
        tmp.unlink(missing_ok=True)


def synchronize(root, apply=False, refresh=False):
    root = root.resolve()
    intro = read(root / 'README.md')
    check_links(root, intro)
    mirror = rewrite_links(intro, '../')
    dst = root / MIRROR
    mismatch = not dst.exists() or read(dst) != mirror
    manifest = root / MANIFEST
    original = json.loads(read(manifest), object_pairs_hook=unique)
    require(isinstance(original, dict), '发行清单须为对象')
    wanted = expected(root)
    changes = sorted(k for k in wanted.keys() | original.keys() if wanted.get(k) != original.get(k))
    if mismatch:
        print('需要同步 ' + MIRROR)
    for name in changes:
        print(('新增 ' if name not in original else '移出 ' if name not in wanted else '更新 ') + name)
    if not mismatch and not changes:
        return len(wanted)
    require(apply, '存在差异，未写入。先审查清单与文件，再选择 --apply 或 --apply --refresh')
    require(refresh or set(changes) <= {'README.md'}, '还有其他分发差异，未写入。确认所有变更后再加 --refresh')
    if mismatch:
        replace(dst, mirror)
    if changes:
        replace(manifest, json.dumps(wanted, ensure_ascii=False, indent=2) + '\n')
    return len(wanted)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--apply', action='store_true', help='生成 GitHub 镜像并刷新 README 摘要')
    parser.add_argument('--refresh', action='store_true', help='允许一起刷新全部白名单文件及摘要')
    args = parser.parse_args()
    if args.refresh and not args.apply:
        parser.error('--refresh 需同时指定 --apply')
    print('首页和发行清单核对完成，共', synchronize(ROOT, args.apply, args.refresh), '个分发文件。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit('核对失败。' + str(exc))
