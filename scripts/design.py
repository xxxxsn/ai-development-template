"""按版本保存设计证据。只登记经过授权的真实文件，不从点击次数推断进度。"""
from __future__ import annotations

import argparse
import re
from pathlib import PurePosixPath

from kit import (BOARD, HEAD, TODAY, read, table, commit_files, dump, ensure_workspace, load,
                 safe, workspace)
from product import (DOCUMENTS, decode, digest, feature_paths, require, slot, source, summary)
from product_prompts import ACTIONS, STAGES

INDEX = 'ai/design.json'
ARCHIVE = 'docs/00-project/design'
KEYS = ('create', 'revise', 'gaps', 'docs', 'audit')
LABELS = dict(done='已有记录', review='待核对', blocked='待处理', pending='待进行',
              changed='依据已变', skipped='可跳过')
VERSION = re.compile(r'v[0-9]{3,6}')
LIMIT = 1024 * 1024


def version_ok(value):
    return isinstance(value, str) and VERSION.fullmatch(value) and value == f'v{int(value[1:]):03}' and value != 'v000'


def checked_path(root, name):
    require(isinstance(name, str) and 0 < len(name) <= 250 and not re.search(r'[\x00-\x1f<>|"?*]', name),
            '需要可移植的协作根相对路径')
    parts = PurePosixPath(name).parts
    require(parts and not any(x.startswith('.') for x in parts)
            and name.lower().endswith(('.md', '.html', '.htm')), '限非隐藏的 Markdown 或 HTML 文件')
    return safe(root, name)


def text(root, name):
    data = source(checked_path(root, name), 6 * LIMIT)
    require(data.strip(), '文件为空 ' + name)
    return data


def index(root):
    f = safe(root, INDEX)
    project = load(root)['project']['code']
    if not f.exists():
        archive = safe(root, ARCHIVE)
        require(not archive.exists() or archive.is_dir() and not any(archive.iterdir()),
                '已有设计报告但索引缺失，请恢复 ai/design.json')
        return {'schema': 1, 'project': project, 'events': []}, None
    raw = source(f, 4 * LIMIT)
    obj = decode(raw)
    ev = obj.get('events')
    require(obj.get('schema') == 1 and obj.get('project') == project and isinstance(ev, list)
            and 0 < len(ev) <= 2000, '设计索引内容或项目代号不符')
    local_version = 0
    for i, e in enumerate(ev, 1):
        require(isinstance(e, dict) and e.get('number') == i and e.get('stage') in KEYS
                and e.get('mode') in ('local', 'formal') and version_ok(e.get('version'))
                and type(e.get('issues')) is int and e['issues'] >= 0
                and isinstance(e.get('files'), dict) and 0 < len(e['files']) <= 60
                and isinstance(e.get('basis'), dict) and len(e['basis']) <= 300,
                '设计记录结构异常')
        stage, token = e['stage'], e['version']
        if e['mode'] == 'local':
            if stage in ('create', 'revise'):
                require((stage == 'create') == (local_version == 0) and int(token[1:]) > local_version,
                        '原型版本顺序异常')
                local_version = int(token[1:])
            require(int(token[1:]) == local_version, '登记成果不属于当前版本')
        else:
            require(stage not in ('create', 'revise'), '正式原型需由审核记录提供')
        if stage in ('gaps', 'audit'):
            path = f"{ARCHIVE}/{e['mode']}/{token}/{i:04}-{stage}.md"
            require(list(e['files']) == [path] and e['basis'], '报告与依据不完整')
        else:
            require(not e['issues'], '发现非检查阶段的问题数')
        for files in (e['files'], e['basis']):
            for path, sha in files.items():
                checked_path(root, path)
                require(isinstance(sha, str) and re.fullmatch('[a-f0-9]{64}', sha), '设计记录摘要异常')
    return obj, raw


def evidence_paths(root):
    data, _ = index(root)
    return {p for e in data['events'] for key in ('files', 'basis') for p in e[key]}


def immutable_files(root):
    """原型与报告只允许另存。可编辑工作文档以其最新登记为准，不能用旧摘要误报。"""
    data, _ = index(root)
    return {path: sha for e in data['events'] if e['stage'] != 'docs' for path, sha in e['files'].items()}


def scope(root, review):
    data, raw = index(root)
    mode = 'local' if review['status'] == 'inactive' else 'formal'
    events = [e for e in data['events'] if e['mode'] == mode]
    if mode == 'local':
        version = events[-1]['version'] if events else ''
    else:
        version = 'v%03d' % review['revision'] if review['revision'] else ''
    latest = {e['stage']: e for e in events if e['version'] == version}
    return data, raw, mode, version, latest


def formal_files(review):
    prefix = slot(review['revision'])
    docs = [prefix + '/' + name for name in DOCUMENTS]
    for task in review.get('tasks', {}).values():
        docs.extend(feature_paths(task).values())
    return prefix + '/prototype.html', docs


def base_files(review, latest, mode):
    if mode == 'formal':
        return [formal_files(review)[0]]
    e = latest.get('revise') or latest.get('create')
    return list(e['files']) if e else []


def docs_files(review, latest, mode):
    paths = formal_files(review)[1] if mode == 'formal' and review['status'] == 'ready' else []
    return sorted(set(paths) | set(latest.get('docs', {}).get('files', {})))


def changed(root, event):
    for mapping in (event['files'], event['basis']):
        for p, sha in mapping.items():
            try:
                if digest(text(root, p)) != sha:
                    return True
            except (OSError, ValueError):
                return True
    return False


def record(a):
    root = a.root.resolve()
    ensure_workspace(root)
    review = summary(root)
    require(review['status'] not in ('invalid', 'stale'), '先修复产品审核记录')
    data, raw, mode, version, latest = scope(root, review)
    kind = a.stage
    paths = a.file
    require(len(set(p.casefold() for p in paths)) == len(paths), '同次登记的路径不可重复或仅大小写不同')
    require(version_ok(a.version), '版本示例 v001、v012、v1000')
    report = kind in ('gaps', 'audit')
    require(0 < len(paths) <= (60 if kind == 'docs' else 1), '原型或检查报告限一份，文档最多 60 份')
    require((report and a.issues is not None and a.issues >= 0) or (not report and a.issues is None),
            '仅遗漏与一致性报告必须指定 --issues 未解决问题数，不能为负数')
    require(not a.confirm or kind == 'docs' and mode == 'local', '仅普通项目登记开发文档使用 --confirm 确认原型')
    basis = []
    if kind in ('create', 'revise'):
        require(mode == 'local', '正式审核的原型请使用 product import')
        require(kind == ('revise' if version else 'create'), '已有原型用 revise，首份用 create')
        require(not version or int(a.version[1:]) > int(version[1:]), '修改原型需要递增版本')
        require(paths[0].lower().endswith(('.html', '.htm')), '原型需要 HTML 文件')
        require(all(paths[0].casefold() not in {n.casefold() for n in e['files']}
                    for e in data['events']), '请以新路径保存原型，保留历史原件')
    else:
        require(version and version == a.version, '需要当前版本的实际原型，先用 product progress 核对')
        require(all(p.lower().endswith('.md') for p in paths), '开发文档或报告需要 Markdown 文件')
        basis = base_files(review, latest, mode)
        require(basis, '找不到原型登记')
        original = latest.get('revise') or latest.get('create')
        require(not original or not changed(root, original), '原型已变化，请另存新版并重新核对')
        if kind == 'docs':
            require(a.confirm == '确认原型' if mode == 'local' else review['status'] in ('approved', 'ready'),
                    '请先取得本版原型的明确确认，普通项目登记时附 --confirm 确认原型')
        if kind == 'audit':
            docs = docs_files(review, latest, mode)
            require(docs and (mode == 'local' or review['status'] == 'ready'), '请先登记已确认的文档或准备正式基线')
            require('docs' not in latest or not changed(root, latest['docs']), '登记的文档已变化，请先重新登记文档')
            basis += docs
    anchors = {p.casefold() for p in basis}
    require(not any(p.casefold().startswith(ARCHIVE.casefold() + '/') or p.casefold() in anchors for p in paths),
            '请使用独立的工作文件，不可把依据或归档副本当成新结果')
    inputs = {path: text(root, path) for path in paths}
    links = {path: digest(text(root, path)) for path in basis}
    n = len(data['events']) + 1
    before, edits = {INDEX: raw}, {}
    if report:
        target = f'{ARCHIVE}/{mode}/{a.version}/{n:04}-{kind}.md'
        require(not safe(root, target).exists(), '归档文件已存在，请检查索引')
        before[target] = None
        edits[target] = inputs[paths[0]]
        inputs = {target: inputs[paths[0]]}
    event = dict(number=n, version=a.version, stage=kind, mode=mode, time=TODAY(),
                 files={p: digest(v) for p, v in inputs.items()}, basis=links, issues=a.issues or 0)
    data['events'].append(event)
    edits[INDEX] = dump(data) + '\n'
    require(n <= 2000 and len(edits[INDEX].encode()) <= 4 * LIMIT, '设计索引达到上限，请先归档项目')
    print('设计记录', a.version, kind, '·', '、'.join(inputs))
    print('核对依据', '、'.join(basis) or '本次登记的原件', '· 本次不会批准、切版或开工')
    if report:
        print('未解决问题', a.issues, '· 当前版本与所检查文件应一致，保存前请核实报告原文。')
    if a.apply:
        require(summary(root) == review, '审核现场有变化，请重新预演')
        commit_files(root, edits, before)
        print('已登记至', INDEX)
    else:
        print('仅预演，确认版本与内容无误后附 --apply 保存。')


def candidates(root):
    """未主动登记的原型只作线索，不自动选用或标为已确认。"""
    folder = safe(root, 'docs/03-prototype')
    if not folder.is_dir():
        return []
    out = []
    for p in folder.iterdir():
        if p.suffix.lower() in ('.html', '.htm') and not p.name.startswith('.'):
            rel = p.relative_to(root).as_posix()
            if checked_path(root, rel).is_file():
                out.append(rel)
                if len(out) == 5:
                    break
    return sorted(out)


def progress(root, review=None):
    review = review or summary(root)
    rows = [dict(key=s['key'], title=s['nav'], state='pending', label='待进行',
                 evidence=[], detail='尚未登记该阶段的成果。') for s in STAGES]
    def mark(i, state, detail, files=(), label=''):
        rows[i].update(state=state, label=label or LABELS[state], detail=detail, evidence=list(files))
    def result(idx, advice, blocked=False, issues=()):
        return dict(stages=rows, next=idx, advice=advice, blocked=blocked, issues=list(issues),
                    active=bool(version or review['status'] != 'inactive'), version=version)
    version = ''
    try:
        status = review['status']
        if status in ('stale', 'invalid'):
            raise ValueError('产品审核资料异常')
        data, _, mode, version, latest = scope(root, review)
        if not version:
            files = candidates(root)
            if files:
                mark(0, 'review', '找到未登记的 HTML，请确认要使用的文件。', files)
            note = '已有原型可先核对版本并登记，否则先生成可试用的 HTML。' if files else '复制生成原型提示词，在助手里说出你的想法。'
            if status == 'draft':
                note = '已登记想法，尚无送审原型。先制作 HTML，待用户试用。'
            return result(0, note, status == 'draft')
        base = base_files(review, latest, mode)
        require(base, '缺少原型索引')
        previous = [e for e in data['events'] if e['mode'] == mode and e['stage'] == 'create']
        revised = 'revise' in latest or mode == 'formal' and review['revision'] > 1
        first = list(previous[0]['files']) if previous else ([slot(1) + '/prototype.html'] if revised else base)
        mark(0, 'done', '原型已经登记，需在浏览器试用。', first, '已登记')
        if revised:
            mark(1, 'done', f'当前原型 {version}。修改后需重新确认。', base, '已登记新版')
        else:
            mark(1, 'skipped', '有修改意见时再另存新版。')
        idx = 1 if revised else 0
        if mode == 'local' and changed(root, latest['revise' if revised else 'create']):
            mark(idx, 'changed', '原型缺失或内容已改变，请核对历史，按实际情况另存新版本。', base)
            return result(1, rows[idx]['detail'], True, ['原型与登记内容不符，后续结论不可沿用。'])
        problems = []
        docs = docs_files(review, latest, mode)
        for i, k in ((2, 'gaps'), (3, 'docs'), (4, 'audit')):
            ev = latest.get(k)
            if not ev:
                if i == 3 and docs:
                    mark(i, 'done', '已生成正式资料，仍需核对实际设计与工作文档。', docs, '已建档')
                continue
            files = list(ev['files'])
            stale = changed(root, ev)
            if i == 4:
                stale |= set(ev['basis']) != set(base + docs) or any(
                    latest.get(s, {}).get('number', 0) > ev['number'] for s in ('gaps', 'docs'))
            if stale:
                note = rows[i]['title'] + '的文件或依据有变化，请重新核对并登记。'
                mark(i, 'changed', note, files)
                problems.append(note)
            elif ev['issues']:
                note = f"{rows[i]['title']}还有 {ev['issues']} 个问题待处理。"
                mark(i, 'blocked', note, files, '待处理 ' + str(ev['issues']))
                problems.append(note)
            else:
                mark(i, 'done', '按本次登记结果，未记录未解决问题。请查原件。' if i != 3
                     else '按已登记版本准备文档，不代表已验收。', files, '已建档' if i == 3 else '已记录')
        if status == 'draft':
            mark(3, 'review', '需确认送审原型和本轮范围。', [slot(review['revision']) + '/REVIEW.md'])
        if problems:
            need = next(i for i in (2, 3, 4) if rows[i]['state'] in ('blocked', 'changed'))
            mark(5, 'blocked', '先处理影响本次任务的设计问题，再重新评审。')
            return result(need, problems[0], True, problems)
        if status in ('draft', 'approved'):
            mark(5, 'blocked', review['message'])
            if status == 'approved':
                return result(3, '原型已确认，先预演 product prepare，再核对资料。', True)
            return result(2 if 'gaps' not in latest else 3, '先完成评审并等待用户确认本版原型，暂不开发。', True)
        if not docs:
            mark(5, 'blocked', '缺少已确认范围的开发文档。')
            return result(2 if 'gaps' not in latest else 3,
                          '先检查遗漏，确认原型和范围后再建档。' if 'gaps' not in latest else '确认当前版原型后生成并登记文档。', True)
        if 'audit' not in latest:
            # 未选择证据登记的既有正式项目不因升级自动改变审批，只提示补核。
            hold = mode == 'local' or bool(data['events'])
            mark(5, 'blocked' if hold else 'review', '请核对实际报告和实施范围，不能以建档代替评审。')
            return result(4, '建议双向核对原型与文档，记录本次结论。', hold)
        tasks = table(read(root, BOARD), HEAD)
        bound = set(review['tasks'].values()) if mode == 'formal' else set()
        working = [t for t in tasks if t[0] in bound and t[4] in ('进行中', '待验收', '已完成')]
        if working:
            note = '、'.join(f"{t[0]} {t[4]}" for t in working)
            mark(5, 'done', '本版任务看板记录 · ' + note, [BOARD], '已有任务记录')
            return result(5, '按实际执行与验收记录继续，不重复开发。')
        mark(5, 'review', '只按用户本轮另行指定的任务开工，进度看实际任务和验收。', [BOARD], '待核实授权')
        return result(5, '核对任务依赖和本轮的明确授权后再开始。')
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        note = '产品或设计记录不完整，请运行 product status 并核对 ai/design.json 与实际文件。'
        mark(5, 'blocked', note)
        return result(2, note, True, [note])


def add_commands(group):
    for cmd, title in [('progress', '查看六阶段状态、证据与建议'), ('record', '登记设计成果和保存报告'),
                       ('action', '输出保存报告、修正或开工前检查提示词')]:
        p = group.add_parser(cmd, help=title, description=title, allow_abbrev=False)
        p.add_argument('--root', type=workspace, default=argparse.SUPPRESS)
        if cmd == 'progress':
            p.add_argument('--json', action='store_true')
        elif cmd == 'action':
            p.add_argument('kind', choices=tuple(ACTIONS))
        else:
            p.add_argument('stage', choices=KEYS)
            p.add_argument('--file', action='append', required=True, help='协作根相对路径，文档可重复指定')
            p.add_argument('--version', required=True, help='当前版本，如 v001')
            p.add_argument('--issues', type=int, help='报告中尚未解决的问题数，含未验证的阻塞项')
            p.add_argument('--confirm', choices=['确认原型'], help='仅用户已明确认可本版原型和范围时使用')
            p.add_argument('--apply', action='store_true', help='实际登记，默认只预演')


def run_design(a):
    if a.action == 'action':
        print(ACTIONS[a.kind])
    elif a.action == 'record':
        record(a)
    else:
        info = progress(a.root.resolve())
        if a.json:
            print(dump(info))
        else:
            print('当前设计进度', info['version'] or '尚未登记')
            for row in info['stages']:
                print(row['title'], '·', row['label'], '·', row['detail'])
                for rel in row['evidence']:
                    print('  ', rel)
            print('建议下一步', info['advice'])
