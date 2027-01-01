"""本机偏好、项目内可共享偏好和六类长期记忆。只有用户显式要求时才读本机配置。"""
import sys
sys.dont_write_bytecode = True
import argparse
import json
from pathlib import Path
import re

from kit import (ROOT, STACKS, BOARD, HEAD, TODAY, cli, clean, commit_files, dump, entry,
                 ensure_workspace, linklike, load, pairs, read, safe, split, table)

KINDS = {
    'project': ('PROJECT_MEMORY', '项目目标与架构', 'ai/PROJECT_CONTEXT.md'),
    'business': ('BUSINESS_MEMORY', '已确认的业务规则', 'docs/00-project/TRACEABILITY.md'),
    'technical': ('TECHNICAL_MEMORY', '技术选择与实现', 'ai/DECISIONS.md'),
    'error': ('ERROR_MEMORY', '故障与修复', 'ai/KNOWN_ISSUES.md'),
    'lesson': ('LESSONS_LEARNED', '复验过的经验', 'ai/MEMORY.md'),
    'preferences': ('USER_PREFERENCES', '项目偏好', 'project.yaml'),
}
FIELDS = {
    'language': ('回复语言', ('zh-CN', 'zh-TW', 'en', 'ja', 'ko')),
    'comment_language': ('注释语言', ('zh-CN', 'zh-TW', 'en', 'ja', 'ko')),
    'stack': ('首选技术栈', ()),
    'documentation': ('中文 Markdown 详略', ('详细', '标准', '简明')),
    'minimize_questions': ('减少非必要询问', bool),
    'unit_tests': ('优先补单元测试', bool),
    'db_comments': ('表与字段中文注释', bool),
    'avoid_dependencies': ('避免无关依赖', bool),
    'update_progress': ('建议维护进度', bool),
    'update_handoff': ('建议保存交接', bool),
}
LANG = {'zh-CN': '中文', 'zh-TW': '繁体中文', 'en': '英文', 'ko': '韩文', 'ja': '日文'}
LOCAL = 'preferences.json'
START = '<!-- PREFERENCES -->'
END = '<!-- ENDPREFERENCES -->'


def path_for(kind):
    return 'ai/memory/' + KINDS[kind][0] + '.md'


def verify(data):
    if not isinstance(data, dict) or set(data) - FIELDS.keys():
        raise ValueError('偏好只允许预定义字段，请检查 preferences --help 和操作手册')
    for key, val in data.items():
        label, options = FIELDS[key]
        if key == 'stack':
            choices = [*STACKS, 'typescript', 'kotlin', 'vite', 'gradle', 'maven']
            if (not isinstance(val, list) or not val or any(x not in choices for x in val)
                    or len(set(val)) != len(val)):
                raise ValueError('技术栈须为不重复列表，可选 ' + ', '.join(choices))
        elif (options is bool and type(val) is not bool) or (options is not bool and val not in options):
            raise ValueError(label + ' 值无效')
    return data


def local(root):
    home = Path.home()
    folder = home / '.ai-kit'
    if not home.is_absolute() or any(linklike(p) for p in [folder, *folder.parents]):
        raise ValueError('偏好目录需要本机用户主目录下的物理路径')
    target = safe(folder, LOCAL)
    business = root.parent if root.name == '.ai-kit' else root
    if (target.is_relative_to(business) or any((p / '.git').exists() for p in target.parents)):
        raise ValueError('本机偏好不可放在项目或 Git 工作区内')
    if not target.exists():
        return folder, None, {}
    if not target.is_file() or target.stat().st_nlink != 1 or target.stat().st_size > 16384:
        raise ValueError('无法安全读取偏好文件')
    raw = read(folder, LOCAL)
    return folder, raw, verify(json.loads(raw, object_pairs_hook=pairs))


def initialize(info, values, preset):
    """仅用于新建。已选配置优先，命令行覆盖在此之后应用。"""
    if not preset:
        for field, key in [('language', 'response_language'), ('comment_language', 'comment_language')]:
            if field in values:
                info['ai'][key] = LANG[values[field]]
        for field, key in [('update_progress', 'auto_update_progress'), ('update_handoff', 'auto_generate_handoff')]:
            if field in values:
                info['ai'][key] = values[field]
    if not preset and not info['technology']['standards'] and values.get('stack'):
        info['technology']['standards'] = [x for x in values['stack'] if x in STACKS]


def middle(values):
    return START + '\n```json\n' + dump(verify(values)) + '\n```\n' + END


def page(kind, values=None):
    _, title, src = KINDS[kind]
    body = f'# {title}\n\n依据请查 [{src}](../../{src})。只索引已经确认的事实，不重复维护原文。\n'
    if kind == 'preferences':
        body += ('\n仅保存经本人选定可共享的偏好。项目配置、已有架构、测试要求和当前指令优先。'
                 '请通过 preferences import 更新标记区，不在此写私人信息或授权。\n\n'
                 + middle(values or {}) + '\n')
    else:
        body += '\n条目依次记录时间、任务或全局范围、结论及可复核的来源。发现变化时请追溯原文并追加更正。\n'
    return body


def pages(values=None):
    return {path_for(k): page(k, values) for k in KINDS}


def project_values(root):
    key = path_for('preferences')
    if not safe(root, key).is_file():
        return {}
    body = read(root, key)
    if START not in body and END not in body:
        return {}
    if body.count(START) != 1 or body.count(END) != 1:
        raise ValueError(key + ' 标记不唯一')
    match = re.search(re.escape(START) + r'\s*```json\n(.*?)\n```\s*' + re.escape(END), body, re.S)
    if not match:
        raise ValueError(key + ' 偏好区格式错误')
    return verify(json.loads(match[1], object_pairs_hook=pairs))


def describe(values):
    def display(v):
        if type(v) is bool:
            return '是' if v else '否'
        return ','.join(v) if isinstance(v, list) else v
    return '，'.join(FIELDS[k][0] + '=' + display(v) for k, v in values.items())


def records(root, kind=None, task=None, query=''):
    for key, (_, label, source) in KINDS.items():
        if kind and key != kind:
            continue
        p = path_for(key)
        if not safe(root, p).is_file():
            continue
        if key == 'preferences':
            entries = [describe(project_values(root))]
        else:
            entries = [x[2:] for x in read(root, p).splitlines() if x.startswith('- ')]
        for line in reversed(entries):
            if not line or query.casefold() not in line.casefold():
                continue
            if task and key != 'preferences' and not re.search(
                    r' · (?:全局|' + re.escape(task) + r') · ', line):
                continue
            yield {'类别': label, '文件': p, '内容': line}


def add_task_context(root, task, level):
    result = []
    try:
        prefs = project_values(root)
        if prefs:
            result.append('项目可共享偏好（配置、架构与验收要求优先）：' + describe(prefs))
        if level != 'core':
            from itertools import islice
            relevant = (x for x in records(root, task=task) if x['文件'] != path_for('preferences'))
            for row in islice(relevant, 3 if level == 'task' else 12):
                result.append('记忆线索 · ' + row['类别'] + ' · ' + row['内容'][:220])
    except (ValueError, OSError):
        result.append('记忆文件需要核对，暂不采纳其中的偏好。')
    return result


def parse_update(assignments, current):
    result = dict(current)
    changed = set()
    for pair in assignments:
        key, sep, raw = pair.partition('=')
        if not sep or key not in FIELDS or key in changed:
            raise ValueError('请使用不重复的 字段=值，可用字段 ' + ', '.join(FIELDS))
        changed.add(key)
        if key == 'stack':
            result[key] = split(raw)
        elif FIELDS[key][1] is bool:
            if raw not in ('true', 'false'):
                raise ValueError('布尔值请使用 true 或 false')
            result[key] = raw == 'true'
        else:
            result[key] = raw
    return verify(result)


def prefs():
    p = cli('本机偏好与共享偏好。字段 ' + ', '.join(FIELDS))
    p.add_argument('action', choices=('show', 'set', 'unset', 'import'), nargs='?', default='show')
    p.add_argument('settings', nargs='*', help='set 传 field=value，unset 传字段名，import 可只选某些字段')
    p.add_argument('--project', action='store_true', help='show 或 unset 操作项目内可共享偏好')
    p.add_argument('--json', action='store_true', help='show 仅输出 JSON')
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    root = a.root.resolve()
    if len(set(a.settings)) != len(a.settings):
        p.error('偏好字段不可重复')
    if a.project and a.action not in ('show', 'unset'):
        p.error('--project 只配合 show 或 unset')
    if a.action == 'show':
        if a.settings or a.apply:
            p.error('show 不接受写入参数')
        values = project_values(root) if a.project else local(root)[2]
        print(dump(values) if a.json else (describe(values) or '暂未设置偏好'))
        return
    if a.json:
        p.error('--json 仅用于 show')
    if a.action != 'import' and not a.settings:
        p.error('请指定要设置或移除的字段')
    if a.action == 'import' or a.project:
        ensure_workspace(root)
        load(root)
        key = path_for('preferences')
        old = read(root, key) if safe(root, key).exists() else None
        body = old if old is not None else page('preferences')
        values = project_values(root)
        if START not in body:
            raise ValueError('现有偏好页由人工维护，请先审查并合并模板标记')
        if a.action == 'import':
            saved = local(root)[2]
            if not saved:
                raise ValueError('暂无本机偏好，请先用 preferences set 设置')
            for k in a.settings or saved:
                if k not in saved:
                    raise ValueError('未找到所选本机偏好')
                values[k] = saved[k]
        folder = root
    else:
        folder, old, values = local(root)
        key = LOCAL
    if a.action == 'set':
        values = parse_update(a.settings, values)
    elif a.action == 'unset':
        for k in a.settings:
            if k not in values:
                raise ValueError('所选偏好不存在')
            del values[k]
    if folder == root:
        text = body.split(START)[0] + middle(values) + body.split(END)[1]
    else:
        text = dump(values) + '\n'
    print(('项目共享' if folder == root else '本机私有') + ' · ' + key + '\n' + dump(values))
    if a.apply:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        commit_files(folder, {key: text}, {key: old})
        if folder != root and sys.platform != 'win32':
            safe(folder, key).chmod(0o600)
        print('已保存。已有项目配置与验收要求未改动。')
    else:
        print('仅预演，追加 --apply 后写入。')


def main():
    p = cli('初始化、检索或追加长期记忆，原始依据仍在项目文件中')
    p.add_argument('action', choices=('init', 'add', 'list', 'search'), nargs='?', default='list')
    p.add_argument('query', nargs='?', default='')
    p.add_argument('--kind', choices=KINDS)
    p.add_argument('--task', help='指定已登记任务，查询时同时展示全局记忆')
    p.add_argument('--text', help='简明结论，避免个人信息和秘密')
    p.add_argument('--source', help='协作根内已有的 Markdown 依据路径')
    p.add_argument('--apply', action='store_true')
    p.add_argument('--json', action='store_true')
    a = p.parse_args()
    root = a.root.resolve()
    load(root)
    if a.task and a.task not in {x[0] for x in table(read(root, BOARD), HEAD)}:
        raise ValueError('未登记的任务')
    if a.action in ('list', 'search'):
        if a.apply or a.text or a.source or (a.action == 'search' and not a.query.strip()):
            p.error('查询请提供检索词，不使用写入参数')
        result = list(records(root, a.kind, a.task, a.query))
        print(dump(result) if a.json else '\n'.join(x['文件'] + ' · ' + x['内容'] for x in result)
              or '暂无符合条件的记忆。未接入长期记忆的旧项目可先执行 memory init。')
        return
    ensure_workspace(root)
    if a.query or a.json:
        p.error('写入不接受查询词或 --json')
    if a.action == 'init':
        if a.task or a.text or a.source or a.kind:
            p.error('init 只补齐缺页')
        edits = {k: v for k, v in pages().items() if not safe(root, k).exists()}
        before = {k: None for k in edits}
    else:
        if not a.kind or a.kind == 'preferences' or not a.text or not a.source:
            p.error('add 需要 --kind、--text、--source。偏好请用 preferences import')
        key = path_for(a.kind)
        source = clean(a.source)
        if (not source.endswith('.md') or not safe(root, source).is_file()
                or source.casefold().startswith('ai/memory/') or ' · ' in source):
            raise ValueError('依据应为已有的项目 Markdown 原文，不可循环引用记忆页')
        value = clean(a.text, '结论', 400)
        if ' · ' in value or re.search(r'(?i)(password|passwd|token|secret|authorization|api[ _-]?key|密钥|密码|口令)\s*[:=：]|gh[pousr]_|sk-[a-z0-9]{16}|bearer\s+\S+|://[^\s/]*@', value):
            raise ValueError('请脱敏并去掉条目分隔符')
        old = read(root, key) if safe(root, key).exists() else None
        body = old if old is not None else page(a.kind)
        if not body.startswith('# ' + KINDS[a.kind][1] + '\n'):
            raise ValueError('同名页已含自定义内容，请先审查，不自动修改')
        suffix = f" · {a.task or '全局'} · {value} · {source}"
        if any(line.endswith(suffix) for line in body.splitlines()):
            raise ValueError('该条记忆已存在，未重复追加')
        line = f"- {TODAY()}{suffix}"
        print(line)
        edits, before = {key: body.rstrip() + '\n\n' + line + '\n'}, {key: old}
    print('涉及文件：' + ('、'.join(edits) or '无'))
    if a.apply and edits:
        commit_files(root, edits, before)
        print('长期记忆已更新。')
    elif edits:
        print('仅预演，追加 --apply 后写入。')


if __name__ == '__main__':
    if sys.argv[1:2] == ['preferences']:
        del sys.argv[1]
        entry(prefs)
    else:
        entry(main)
