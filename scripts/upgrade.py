"""从新版母版升级已生成项目的协作工具，或按本机备份回退。默认只预览。"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True
from kit import ROOT, VERSION, dump, entry, linklike, load, pairs, safe

BASELINE = '.ai-template/baseline.json'
LEGACY = 'scripts/upgrade-legacy.json'
MANIFEST = 'scripts/distribution.json'
RELEASE = '2.3.0'
PANEL_FILES = ('scripts/dashboard.html', 'scripts/prompt_center.html', 'scripts/product_panel.html')
ENTRIES = ('AGENTS.md', 'CLAUDE.md')
ID = r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}-[0-9a-f]{24}'


def managed(name):
    """白名单进一步收窄发行清单，绝不把业务、工作记录或密钥包含在更新里。"""
    if name in (*ENTRIES, 'aikit.py', '协作手册.md', '验证说明.md', *PANEL_FILES):
        return True
    return name != MANIFEST and bool(re.fullmatch(
        r'(scripts/.+\.(py|json|md)|examples/[^/]+\.(yaml|md)|'
        r'(rules|standards|templates|prompts)/.+\.md)', name))


def baseline_text(manifest: dict) -> str:
    """供初始化和升级共用。只保存文件名与发行摘要，绝不记录用户文件内容。"""
    digest_map = {k: manifest[k] for k in sorted(manifest) if managed(k)}
    return dump({'format': 1, 'release': RELEASE, 'schema': VERSION,
                 'managed': digest_map}) + '\n'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def normalized(data):
    return data.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n').encode()


def expect(condition, msg):
    if not condition:
        raise ValueError(msg)


def check_chain(path):
    for parent in (path, *path.parents):
        expect(not linklike(parent), '路径含符号链接或目录联接：' + str(parent))


def disjoint(a, b):
    return a != b and a not in b.parents and b not in a.parents


def raw(root, name):
    path = safe(root, name)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    expect(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, '要求独立普通文件：' + name)
    return path.read_bytes()


def parse(data, label):
    expect(data is not None, '缺少文件：' + label)
    obj = json.loads(data.decode('utf-8-sig'), object_pairs_hook=pairs)
    expect(isinstance(obj, dict), label + ' 结构错误')
    return obj


def check_map(data):
    expect(isinstance(data, dict) and data, '缺少文件摘要')
    names = set()
    for key, value in data.items():
        safe(ROOT, key)
        expect(key.casefold() not in names and isinstance(value, str)
               and re.fullmatch('[a-f0-9]{64}', value), '文件清单无效：' + key)
        names.add(key.casefold())


def project(arg):
    target = Path(os.path.abspath(arg.expanduser()))
    check_chain(target)
    expect(disjoint(ROOT, target) and target.is_dir(), '目标必须是母版外已有的独立工作区')
    expect('.git' not in [s.lower() for s in target.parts], '拒绝使用 Git 管理目录')
    if not safe(target, 'ai/TASK_BOARD.md').is_file():
        child = safe(target, '.ai-kit')
        if child.is_dir() and safe(child, 'ai/TASK_BOARD.md').is_file():
            target = child
    elif safe(target, '.ai-kit/ai/TASK_BOARD.md').is_file():
        raise ValueError('同时发现根目录与独立子目录两套看板，请先明确要升级的工作区')
    expect(not safe(target, MANIFEST).exists(), '目标是发行母版，不能按项目升级')
    for key in ('project.yaml', 'ai/TASK_BOARD.md', 'ai/PROJECT_CONTEXT.md',
                'docs/00-project/TRACEABILITY.md'):
        expect(safe(target, key).is_file(), '目标缺少协作项目标识：' + key)
    return target


def release_files():
    manifest = parse(raw(ROOT, MANIFEST), '新版发行清单，请在干净新版母版执行')
    check_map(manifest)
    files = {}
    for name, digest in manifest.items():
        if not managed(name):
            continue
        data = raw(ROOT, name)
        expect(data is not None and sha(normalized(data)) == digest,
               '母版内容与发行清单不匹配：' + name)
        files[name] = normalized(data)
    for required in (LEGACY, 'aikit.py', 'scripts/upgrade.py', 'scripts/kit.py',
                     'scripts/product_prompts.py', 'scripts/design.py', 'scripts/resume.py', *PANEL_FILES):
        expect(required in files, '新版母版清单缺少 ' + required)
    return files, baseline_text(manifest).encode()


def old_hashes(root, meta, legacy, current):
    """每个已知历史版本独立保存相对 2.0.0 的增量。只信任母版中的发行摘要。"""
    obj = parse(legacy, LEGACY)
    previous = ('2.1.0', '2.2.0', '2.2.1', '2.2.2', '2.2.3')
    for key in ('2.0.0', '2.0.1', *previous):
        check_map(obj.get(key))
    if meta is not None:
        try:
            data = parse(meta, BASELINE)
        except ValueError as exc:
            raise ValueError(BASELINE + ' 损坏，请从原项目的可信版本恢复') from exc
        expect(set(data) == {'format', 'release', 'schema', 'managed'}
               and type(data['format']) is int and data['format'] == 1
               and data['schema'] == VERSION, BASELINE + ' 格式或配置结构号不受支持')
        release = data['release']
        expect(release in (*previous, RELEASE), '不支持该版本的基线，拒绝降级或改写')
        known = current if release == RELEASE else obj['2.0.0'] | obj[release]
        # 顺序和换行可不同；任何条目的缺失、替换或新增都不能变成授权覆盖的依据。
        expect(data['managed'] == known,
               BASELINE + ' 与对应版本发行摘要不一致，请确认母版并恢复原始基线')
        return {k: {v} for k, v in known.items()}, release
    # 这些文件只存在于引入基线后的发行版。不可把缺失元数据的新工作区当成 2.0.x。
    if any(safe(root, path).exists() for path in ('scripts/upgrade-legacy.json', 'scripts/upgrade.py')):
        raise ValueError('缺少 ' + BASELINE + '，请先从原项目可信版本恢复，不能按 2.0.x 识别')
    old = {k: {v} for k, v in obj['2.0.0'].items()}
    for key, digest in obj['2.0.1'].items():
        old[key].add(digest)
    matches = 0
    for key in ('scripts/kit.py', 'scripts/init-project.py',
                'scripts/check-project.py', 'scripts/update-task.py'):
        data = raw(root, key)
        if data is not None and sha(normalized(data)) in old[key]:
            matches += 1
    expect(matches >= 2, '无法可靠识别 2.0.x 工作区，请找回 ' + BASELINE + ' 或手工对照合并')
    return old, '2.0.0 / 2.0.1（按文件识别）'


def upgrade_plan(root):
    load(root)
    files, baseline = release_files()
    meta = raw(root, BASELINE)
    current_map = parse(baseline, BASELINE)['managed']
    prior, version = old_hashes(root, meta, files[LEGACY], current_map)
    print('协作工具基线：' + version + ' → ' + RELEASE + '，配置结构：' + VERSION)
    changes, conflicts = {}, []
    for name, payload in files.items():
        old = raw(root, name)
        if old is None:
            if name in prior:
                conflicts.append('原发行文件已删除：' + name)
            else:
                changes[name] = (None, payload)
            continue
        try:
            current = normalized(old)
        except UnicodeError:
            current = None
        if current == payload:
            continue
        if current is not None and sha(current) in prior.get(name, set()):
            changes[name] = (old, payload)
        elif name in ENTRIES:
            print('保留自有助手入口，请人工核对新版约定：' + name)
        elif sha(payload) in prior.get(name, set()):
            print('上游未变，保留本地定制：' + name)
        else:
            conflicts.append('本地已定制或新增文件重名：' + name)
    if version != RELEASE:
        changes[BASELINE] = (meta, baseline)
    return changes, conflicts


def backup_root(root):
    user = Path.home()
    expect(user.is_absolute(), '无法定位用户主目录')
    local = user / '.ai-kit' / 'backups' / sha(os.fsencode(os.path.normcase(root)))
    check_chain(local)
    expect(disjoint(local, root) and disjoint(local, ROOT), '备份不能存到项目或母版中')
    expect(not any(os.path.lexists(p / '.git') for p in (local, *local.parents)),
           '用户备份目录位于 Git 工作区内，拒绝存放备份')
    return local


def create_backup(root, changes):
    parent = backup_root(root)
    ident = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
    records = {}
    for name, (old, new) in changes.items():
        records[name] = {
            'before': base64.b64encode(old).decode('ascii') if old is not None else None,
            'after': sha(new),
        }
    blob = dump({'id': ident, 'project': parent.name, 'changes': records}).encode()
    ident += '-' + sha(blob)[:24]
    for directory in [parent.parent.parent, parent.parent, parent]:
        directory.mkdir(mode=0o700, exist_ok=True)
        check_chain(directory)
    dest = parent / ident
    dest.mkdir(mode=0o700)
    with (dest / 'backup.json').open('xb') as fp:
        fp.write(blob)
        fp.flush()
        os.fsync(fp.fileno())
    print('备份 ID：' + ident, flush=True)
    return ident


def rollback_plan(root, ident):
    expect(re.fullmatch(ID, ident), '备份 ID 格式错误，请勿填写路径')
    folder = backup_root(root)
    data = raw(folder, ident + '/backup.json')
    expect(data is not None and sha(data)[:24] == ident[-24:], '备份不存在或摘要不匹配')
    obj = parse(data, '备份')
    expect(obj.get('id') == ident[:-25] and obj.get('project') == folder.name
           and isinstance(obj.get('changes'), dict), '备份所属项目或结构不符')
    changes, conflicts = {}, []
    for name, item in obj['changes'].items():
        expect((name == BASELINE or managed(name)) and isinstance(item, dict), '越界备份项目')
        cur = raw(root, name)
        previous = item['before']
        expect(previous is None or isinstance(previous, str), '备份文件数据格式错误')
        previous = None if previous is None else base64.b64decode(previous, validate=True)
        if cur == previous:
            continue
        if cur is None or sha(cur) != item['after']:
            conflicts.append('升级后发生变化：' + name)
        else:
            changes[name] = (cur, previous)
    return changes, conflicts


@contextmanager
def project_lock(root):
    lock = safe(root, '.ai-kit.lock')
    try:
        fp = lock.open('x', encoding='ascii')
    except FileExistsError as exc:
        raise ValueError('其他操作占用 .ai-kit.lock，请先检查实际进程') from exc
    try:
        with fp:
            fp.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def replace_one(root, name, expected, data):
    check_chain(root)
    dest = safe(root, name)
    expect(raw(root, name) == expected, '写入前原文件已变动：' + name)
    if data is None:
        dest.unlink()
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    safe(root, name)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('wb', dir=dest.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(data)
            fp.flush()
            os.fsync(fp.fileno())
        check_chain(root)
        expect(raw(root, name) == expected, '提交前文件已变动：' + name)
        if expected is None:
            # 不允许把刚出现的重名文件替换掉。
            os.link(tmp, dest)
        else:
            tmp.chmod(stat.S_IMODE(dest.stat().st_mode) & 0o777)
            os.replace(tmp, dest)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def execute(root, changes, rollback):
    if not rollback:
        for name, (before, _) in changes.items():
            expect(raw(root, name) == before, '备份前文件已变化：' + name)
        create_backup(root, changes)
    done = []
    try:
        for name, pair in changes.items():
            replace_one(root, name, *pair)
            done.append(name)
    except Exception:
        for name in reversed(done):
            try:
                replace_one(root, name, *reversed(changes[name]))
            except (OSError, ValueError):
                print('自动恢复受阻，请核对备份：' + name, file=sys.stderr)
        raise


def run(root, args):
    if args.rollback:
        print('回滚预检：' + args.rollback)
        changes, conflicts = rollback_plan(root, args.rollback)
    else:
        changes, conflicts = upgrade_plan(root)
    for name, (before, after) in changes.items():
        print(('新增 ' if before is None else '移除新增 ' if after is None else '替换 ') + name)
    for msg in conflicts:
        print('冲突：' + msg)
    if conflicts:
        print('存在冲突，整批未写入；请保留定制并人工核对。')
        return 1
    if not changes:
        print('无需变更。')
        return 0
    if args.apply:
        execute(root, changes, args.rollback)
        print(('回滚' if args.rollback else '升级') + '完成。请复核项目及实际测试。')
    else:
        print('仅预演，未写入。核对后追加 --apply。')
    return 0


def main():
    p = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    p.add_argument('--target', required=True, type=Path, help='外部项目根目录或其 .ai-kit')
    p.add_argument('--rollback', metavar='备份ID', help='恢复到对应升级之前的文件内容')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='执行升级或回滚')
    mode.add_argument('--check', action='store_true', help='只预演，与默认行为一致')
    args = p.parse_args()
    expect(args.rollback is None or re.fullmatch(ID, args.rollback), '请使用真实备份 ID')
    expect(safe(ROOT, MANIFEST).is_file(), '升级和回滚请使用新版发行母版')
    root = project(args.target)
    print('协作工作区：' + str(root))
    if args.apply:
        with project_lock(root):
            return run(root, args)
    return run(root, args)


if __name__ == '__main__':
    entry(main)
