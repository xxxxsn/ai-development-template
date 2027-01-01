"""分派任务、核对并行边界与契约。默认只读，创建工作树需另行显式操作。"""
import sys
sys.dont_write_bytecode = True
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import unicodedata

from kit import (BOARD, HEAD, REGISTER, REG, MISSING, TODAY, clean, cli, commit_files, dump, entry,
                 ensure_workspace, linklike, pairs, read, safe, split, table, validate)

TEAM = 'ai/team.json'


def business(root):
    return root.parent if root.name == '.ai-kit' else root


def expect(ok, msg):
    if not ok:
        raise ValueError(msg)


def normalized(name):
    return unicodedata.normalize('NFC', name.casefold())


def in_scope(path, scopes, *, exact=False):
    # 发现潜在冲突时从严合并大小写，核对实际修改时则要求与声明的路径完全一致。
    if exact:
        return any(path == p or path.startswith(p + '/') for p in scopes)
    key = normalized(path)
    return any(key == normalized(p) or key.startswith(normalized(p) + '/') for p in scopes)


def guard_scope(root, path):
    clean(path, '范围')
    safe(business(root), path)
    expect(not re.search(r'[*?"<>]|(?:^|/)(?:\.env(?:\.|$)|\.ssh(?:/|$)|\.git(?:/|$))', path, re.I),
           '范围须为明确且非敏感的目录或文件，不接受通配符')
    prefix = '.ai-kit/' if root.name == '.ai-kit' else ''
    reserved = [prefix + x for x in ('ai', '.ai-template', 'project.yaml', 'AGENTS.md', 'CLAUDE.md',
                                      'docs/00-project/TRACEABILITY.md', 'docs/00-project/ARTIFACTS.md')]
    expect(not in_scope(path, reserved) and not any(in_scope(r, [path]) for r in reserved),
           '共享的任务、配置或追踪文件由集成负责人统一维护，请缩小范围')


def assignments(root, raw=None):
    if raw is None:
        if not safe(root, TEAM).exists():
            return {}
        raw = read(root, TEAM)
    data = json.loads(raw, object_pairs_hook=pairs)
    expect(isinstance(data, dict), 'ai/team.json 应以任务号为键')
    for task, item in data.items():
        expect(re.fullmatch(r'T-\d{3,}', task) and isinstance(item, dict)
               and set(item) == set('owner branch worktree scope contracts active updated note'.split()),
               '认领记录格式错误')
        for k in ('owner', 'branch', 'worktree', 'updated', 'note'):
            clean(item[k], k)
        expect(item['owner'] not in MISSING and type(item['active']) is bool, '负责人或认领状态不正确')
        branch, folder = item['branch'], item['worktree']
        expect(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9/_-]{0,120}', branch)
               and '//' not in branch and not branch.endswith('/') and branch.lower() not in ('head', 'main', 'master'),
               '分支请使用独立英文代号，可含数字、短横线、斜线及下划线')
        expect(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,70}', folder), '工作树名称应为单个英文目录名')
        safe(business(root).parent, folder)
        expect(isinstance(item['scope'], list) and item['scope'] and isinstance(item['contracts'], dict),
               '范围或契约格式错误')
        for path in item['scope']:
            guard_scope(root, path)
        for k, digest in item['contracts'].items():
            expect(re.fullmatch(r'(?:API|DB|F|R|QA)-\d{3,}', k) and isinstance(digest, str)
                   and re.fullmatch(r'[a-f0-9]{64}', digest), '契约版本错误')
    return data


def contracts(root, ids):
    registry = {k: p for k, _, p in table(read(root, REGISTER), REG)}
    result = {}
    for ident in ids:
        expect(ident in registry, '契约编号未登记 ' + ident)
        name = registry[ident]
        content = read(root, name)
        expect(not ('〈' in content and '〉' in content), '契约尚未定稿 ' + ident)
        result[ident] = hashlib.sha256((name + '\n' + content).encode()).hexdigest()
    return result


def audit_team(root, rows, overrides, errors, warnings):
    try:
        data = assignments(root, overrides.get(TEAM))
        states = {r[0]: r for r in rows}
        active = {}
        for key, item in data.items():
            expect(key in states, '协作任务未登记 ' + key)
            if not item['active']:
                continue
            row = states[key]
            if row[4] not in ('进行中', '待验收', '阻塞') or item['owner'] != row[5]:
                errors.append(key + ' 状态或负责人和认领不一致，请通过 team 协调释放或转交')
            for prior, old in active.items():
                for field, label in [('branch', '分支'), ('worktree', '工作树'), ('scope', '修改路径')]:
                    left = item[field] if field == 'scope' else [item[field]]
                    right = old[field] if field == 'scope' else [old[field]]
                    if any(in_scope(p, right) for p in left) or any(in_scope(p, left) for p in right):
                        errors.append(f'{key} 与 {prior} 的{label}冲突')
            active[key] = item
            try:
                if contracts(root, item['contracts']) != item['contracts']:
                    warnings.append(key + ' 共享契约已变动，需重新评审和确认')
            except (ValueError, OSError):
                warnings.append(key + ' 共享契约不可用，需暂停联调')
    except (ValueError, OSError) as exc:
        errors.append('协作记录无效：' + str(exc))


def check_owner(data, task, owner):
    item = data.get(task)
    expect(item and item['active'], '任务没有活跃的认领')
    expect(item['owner'] == owner, '认领人不一致，请先协调原负责人')
    return item


def register(root, row, item, edits, old):
    original = read(root, TEAM) if safe(root, TEAM).exists() else None
    data = assignments(root, original) if original is not None else {}
    expect(not data.get(row[0], {}).get('active'), '任务已被认领，不能重复认领')
    data[row[0]] = item
    old[TEAM] = original
    edits[TEAM] = dump(data) + '\n'


def close_if_done(root, row, edits, old):
    original = read(root, TEAM)
    data = assignments(root, original)
    item = data.get(row[0])
    if not item or not item['active']:
        return
    expect(row[5] == item['owner'], '请通过 team transfer 转交后再修改负责人')
    if row[4] not in ('已完成', '已取消', '未开始'):
        return
    if row[4] == '已完成':
        expect(contracts(root, item['contracts']) == item['contracts'], '契约已变化，请复核并用 team renew 确认')
    item.update(active=False, note='任务转为' + row[4], updated=TODAY())
    old[TEAM] = original
    edits[TEAM] = dump(data) + '\n'


def git(project, *args, preserve=False):
    from doctor import executable
    binary = executable('git', project)
    expect(binary and not linklike(project / '.git') and (project / '.git').exists(),
           '请使用可信 Git 和独立仓库')
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ('PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TMP', 'TEMP')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS='1')
    try:
        result = subprocess.run([binary, '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=' + os.devnull,
                                 *args], cwd=project, env=env, capture_output=True, timeout=60,
                                stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ValueError('Git 操作超时，请检查工作树并手动核实结果') from None
    expect(result.returncode == 0, 'Git 操作未完成，请核对当前仓库、分支名、已有工作树与权限')
    content = result.stdout.decode('utf-8-sig', 'strict')
    return content if preserve else content.strip()


def worktree(root, item, apply):
    project = business(root)
    expect(Path(git(project, 'rev-parse', '--show-toplevel')).resolve() == project, '项目不是 Git 工作区根')
    dest = safe(project.parent, item['worktree'])
    expect(not dest.exists(), '同级工作树路径已存在，请先核对')
    expect(not git(project, 'branch', '--list', item['branch']), '分支已存在，请核实工作分配')
    head = git(project, 'rev-parse', '--verify', 'HEAD')
    tracked = [TEAM, BOARD, 'project.yaml', 'aikit.py']
    if item['contracts']:
        registry = {k: p for k, _, p in table(read(root, REGISTER), REG)}
        tracked += [REGISTER, *(registry[k] for k in item['contracts'])]
    # 锁定实际创建所用提交，防止主工作区已更新契约而新工作树拿到旧版。
    for name in dict.fromkeys(tracked):
        rel = safe(root, name).relative_to(project).as_posix()
        raw = git(project, 'cat-file', 'blob', head + ':' + rel, preserve=True)
        expect(raw.replace('\r\n', '\n').replace('\r', '\n') == read(root, name),
               '请先核对并提交认领、契约和关联项目资料，再创建工作树')
    print('在项目同级新建 ' + item['worktree'] + '，分支 ' + item['branch'] + '，基于 ' + head)
    if apply:
        git(project, 'worktree', 'add', '-b', item['branch'], '--', str(dest), head)
        print('已创建独立工作树。运行 team check 核对后工作。未提交、未合并、未推送。')
    else:
        print('只预演。仅对信任的项目和 Git 配置添加 --apply。')


def check_scope(root, key, item, base):
    from impact import get_changes
    project = business(root)
    expect(git(project, 'branch', '--show-current') == item['branch'], '实际分支与分工不符')
    expect(project.name == item['worktree'], '当前目录与分配的工作树名称不同')
    files = get_changes(root, base)
    prefix = '.ai-kit/' if root.name == '.ai-kit' else ''
    def own(name):
        rel = name.removeprefix(prefix)
        return ((not prefix or name.startswith(prefix)) and
                (rel == f'ai/tasks/{key}/RESUME.md' or
                 re.fullmatch(r'ai/sessions/(?:\d{4}-\d\d-\d\d-' + key + r'-[a-f0-9]{8}|' +
                              key + r'-verify-[a-f0-9]{16})\.md', rel)))
    return sum(not in_scope(f, item['scope'], exact=True) and not own(f) for f in files), len(files)


def main():
    p = cli(__doc__)
    p.add_argument('action', nargs='?', default='list',
                   choices=['list', 'claim', 'transfer', 'renew', 'release', 'check', 'worktree'])
    p.add_argument('task', nargs='?', help='任务号，如 T-004')
    p.add_argument('--owner', help='认领人或当前负责人')
    p.add_argument('--to', help='转给新的负责人')
    p.add_argument('--scope', help='可修改的业务根相对路径，英文逗号分隔')
    p.add_argument('--branch', help='独立 Git 分支，默认 ai/t-编号')
    p.add_argument('--worktree', help='项目同级的新目录名称，默认 项目代号-任务号')
    p.add_argument('--contract', help='需固定的已登记契约编号，英文逗号分隔')
    p.add_argument('--next', help='下一步操作')
    p.add_argument('--note', help='转交、释放或确认契约的依据')
    p.add_argument('--changed', action='store_true', help='检查当前工作树、分支和未提交路径是否越界')
    p.add_argument('--base', help='配合 check 对比 Git 起点，含已提交更改')
    p.add_argument('--json', action='store_true')
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    root = a.root.resolve()
    from kit import load
    conf = load(root)
    original = read(root, TEAM) if safe(root, TEAM).is_file() else None
    data = assignments(root, original) if original is not None else {}
    raw = read(root, BOARD)
    rows = table(raw, HEAD)
    row = next((r for r in rows if r[0] == a.task), None)
    action = a.action
    if a.task and not row:
        p.error('任务未登记')
    if action in ('list', 'check'):
        if a.apply or (action == 'list' and (a.changed or a.base is not None)):
            p.error('只读命令不接受这些选项')
        errors, reminders = [], []
        audit_team(root, rows, {}, errors, reminders)
        if action == 'check':
            e, _, _ = validate(root)
            errors = list(dict.fromkeys([*errors, *e, *reminders]))
        touched = None
        if a.changed or a.base is not None:
            item = data.get(a.task)
            expect(item and item['active'], '检查实际文件请指定已认领任务')
            violations, touched = check_scope(root, a.task, item, a.base)
            if violations:
                errors.append(f'发现 {violations} 个越界变更，请用 git status 和 git diff 在本机核对')
        selected = {k: v for k, v in data.items() if not a.task or k == a.task}
        payload = {'认领': selected, '检查变更数': touched, '错误': errors, '提醒': reminders}
        if a.json:
            print(dump(payload))
        else:
            print('\n'.join(f"{k} · {v['owner']} · {v['branch']} · {v['worktree']} · "
                            f"{'、'.join(v['scope'])} · {'有效' if v['active'] else '已释放'}"
                            for k, v in selected.items()) or '尚无认领。')
            if touched is not None:
                print(f'核对了 {touched} 项变更。')
            for message in dict.fromkeys(errors + reminders):
                print('需处理：' + message)
            if action == 'check' and not errors:
                print('分工核对通过。实际路径核对仅在指定 --changed 或 --base 时执行。')
        return int(bool(errors))
    ensure_workspace(root)
    if not row or not a.owner or a.json or a.changed or a.base is not None:
        p.error('请提供任务号和 --owner，修改操作不使用只读参数')
    owner = clean(a.owner)
    expect(owner not in MISSING, '请选择明确负责人')
    if action == 'claim':
        from transition import change
        expect(row[4] in ('未开始', '进行中'), '任务状态暂不允许认领')
        expect(row[5] in MISSING or row[5] == owner or (data.get(a.task) and not data[a.task]['active']),
               '已有其他负责人，请先协调')
        expect(a.scope and a.next, '请提供 --scope 和 --next')
        name = a.task.lower()
        item = {'owner': owner, 'scope': split(a.scope), 'branch': a.branch or 'ai/' + name,
                'worktree': a.worktree or conf['project']['code'] + '-' + name,
                'contracts': contracts(root, split(a.contract or '-')), 'active': True,
                'updated': TODAY(), 'note': clean(a.note or '首次分工')}
        print(dump(item))
        a.state, a.evidence, a.focus = '进行中', None, None
        a.owner = owner
        return change(a, assignment=item)
    item = check_owner(data, a.task, owner)
    if action == 'worktree':
        issues, _warnings, _ = validate(root)
        expect(not issues and contracts(root, item['contracts']) == item['contracts'], '先修复项目或契约异常')
        return worktree(root, item, a.apply)
    expect(a.note, '请用 --note 写明协调结果')
    item.update(note=clean(a.note), updated=TODAY())
    edits, old = {}, {TEAM: original}
    if action == 'release':
        item['active'] = False
    elif action == 'renew':
        item['contracts'] = contracts(root, split(a.contract) if a.contract is not None else item['contracts'])
    elif action == 'transfer':
        from kit import grid, replace_grid
        expect(a.to and clean(a.to) not in MISSING, '请提供 --to 指定新负责人')
        row[5] = item['owner'] = clean(a.to)
        old[BOARD], edits[BOARD] = raw, replace_grid(raw, HEAD, rows)
        print(grid(HEAD, [row]))
    edits[TEAM] = dump(data) + '\n'
    errs, _, _ = validate(root, edits)
    expect(not errs, '；'.join(errs))
    print(a.task + ' · ' + action + '\n' + dump(item))
    if a.apply:
        commit_files(root, edits, old)
        print('已更新分工，不会自动删除工作树或改变验收结论。')
    else:
        print('仅预演，使用 --apply 写入。')


if __name__ == '__main__':
    entry(main)
