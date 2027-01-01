"""以任务为单位恢复现场。状态始终从看板读取，索引仅记最近动作和交接路径。"""
from datetime import datetime
import re
import json

from kit import (BOARD, HEAD, TRACE, COLUMNS, REGISTER, REG, HANDOFF, FOCUS,
                 read, safe, split, table, stats, focus, TODAY)
from quality import policy, required


def short(value, cap):
    return value if len(value) <= cap else value[:cap - 1] + '…'


def fields(text):
    return dict(re.findall(r'^([^：\n]{1,12})：(.+)$', text, re.M))


def pointer(root, task):
    if not re.fullmatch(r'T-[0-9]{3,}', task):
        raise ValueError('任务编号不合法')
    path = f'ai/tasks/{task}/RESUME.md'
    file = safe(root, path)
    original = read(root, path) if file.exists() else None
    if original is not None and not original.startswith(f'# {task} · 恢复索引\n'):
        raise ValueError('恢复索引有同名文件或标题不一致，请先核对 ' + path)
    return path, original, fields(original or '')


def remember(root, edits, before, task, action, record=None):
    path, prev, data = pointer(root, task)
    latest = record or data.get('最近交接', '-')
    before[path] = prev
    edits[path] = (f'# {task} · 恢复索引\n\n更新时间：{TODAY()}\n\n最近交接：{latest}\n\n'
                   f'下一步：{action.strip()}\n\n此页由脚本维护。状态以 ai/TASK_BOARD.md 为准。'
                   '详细经过请写到 ai/sessions/，不要手改索引。\n')


def choose_task(root, rows, explicit):
    by_id = {x[0]: x for x in rows}
    if explicit:
        if explicit not in by_id:
            raise ValueError('找不到任务 ' + explicit)
        return by_id[explicit], '手动指定，未改变看板焦点'
    key = focus(read(root, FOCUS))
    for state in ('进行中', '待验收'):
        active = [r for r in rows if r[4] == state]
        if active:
            return next((x for x in active if x[0] == key), active[0]), '优先恢复' + state
    available = stats(rows)['可开始']
    if available:
        return by_id[key if key in available else available[0]], '依赖已满足'
    return None, '没有可自动开始的任务，请核对阻塞项、验收及新增范围'


def records(root, task, data, history):
    """优先新索引或旧交接，按记录时间回查旧项目，绝不依赖复制后的文件时间。"""
    session = read(root, HANDOFF).split('<!-- SESSION -->')[1].split('<!-- ENDSESSION -->')[0]
    refs = [data.get('最近交接'), fields(session).get('最近记录')]
    seen, out, issues = set(), [], []
    pattern = re.compile(r'ai/sessions/\d{4}-\d\d-\d\d-' + task + r'-[a-f0-9]{8}\.md')
    def fetch(path):
        if not path or path == '-' or path in seen:
            return
        if not pattern.fullmatch(path):
            if path == refs[0]:
                issues.append('恢复索引路径与任务不一致，请检查 ai/tasks/' + task)
            return
        seen.add(path)
        if not safe(root, path).is_file():
            issues.append('缺少交接文件 ' + path)
            return
        text = read(root, path)
        row = fields(text)
        try:
            stamp = datetime.fromisoformat(row['记录时间'])
            if not text.startswith('# ' + task + ' · ') or stamp.tzinfo is None:
                raise ValueError
        except (ValueError, KeyError):
            issues.append('交接任务或时间格式不符 ' + path)
            return
        return stamp, path, row
    for path in refs:
        item = fetch(path)
        if item:
            out.append(item)
            break
    if history or not out:
        old = []
        for f in sorted(safe(root, 'ai/sessions').glob('*-' + task + '-*.md')):
            item = fetch('ai/sessions/' + f.name)
            if item:
                old.append(item)
        old.sort(key=lambda item: item[0], reverse=True)
        if not out and len(old) > 1 and old[0][0] == old[1][0]:
            issues.append('同秒有多条旧交接，请用 history 逐条核实，未确定先后。')
        out.extend(old)
    return out, issues


def recent_tests(root, task, count):
    """找回未关联的运行记录。展示历史结论，绝不把预览当作审核。"""
    found = []
    for file in safe(root, 'ai/sessions').glob(task + '-verify-*.md'):
        name = 'ai/sessions/' + file.name
        if not re.fullmatch(task + r'-verify-[a-f0-9]{16}\.md', file.name):
            continue
        body = read(root, name)
        try:
            data = json.loads(body.split('<!-- QUALITY-v1 -->\n\n```json\n', 1)[1].split('\n```', 1)[0])
            if data['task'] != task:
                continue
            stamp = datetime.fromisoformat(data['runs'][-1]['time'])
            if stamp.tzinfo is None:
                continue
            verdict = fields(body)['验收结论']
            if verdict in ('通过', '失败', '未执行'):
                found.append((stamp, name, verdict))
        except (IndexError, KeyError, ValueError, TypeError):
            continue
    return [f'{stamp.isoformat()} · {name} · 当时{verdict}' for stamp, name, verdict in sorted(found, reverse=True)[:count]]


def excerpt(root, name, key):
    """同一文档可能登记多个条目。至下一同级或更高级标题为止。"""
    doc = read(root, name)
    head = re.search(r'^(#{1,6})[ \t]+' + re.escape(key) + r'(?=\s|$).*$', doc, re.M)
    if head is None:
        return ''
    body = doc[head.end():]
    part = re.split(r'^#{1,' + str(len(head[1])) + r'}\s', body, 1, re.M)[0]
    return short(' '.join(part.split()), 360)


def build(root, conf, rows, explicit, level, limit, warnings):
    task, reason = choose_task(root, rows, explicit)
    key = task[0] if task else '无'
    summary = stats(rows)
    project = conf['project']
    ai = conf['ai']
    core = [f"# {short(project['name'], 90)} · 恢复摘要 · {level}",
            f"目标任务：{key}（{reason}）\n快照时间：{TODAY()}。核对分支、代码和证据后再行动。",
            '先读 AGENTS.md 和 ai/DO_NOT_CHANGE.md，核对 ai/PROJECT_CONTEXT.md 与 ai/HANDOFF.md 人工补充区。摘要不代表授权、通过验收或已同步。']
    related, docs, history = [], [], []
    if task:
        meta = {r[0]: r[4] for r in rows}
        deps = '、'.join(f'{k} {meta[k]}' for k in split(task[3])) or '无'
        core.append(f'{task[1]} · {short(task[2], 96)} · {task[4]} · 负责人 {short(task[5], 48)}\n'
                    f'依赖：{short(deps, 110)}\n验收：{short(task[6], 100)}  证据：{short(task[7], 120)}')
        if safe(root, 'ai/team.json').is_file():
            from team import assignments
            assignment = assignments(root).get(key)
            if assignment and assignment['active']:
                core.append('协作边界 · ' + assignment['branch'] + ' · ' + assignment['worktree']
                            + ' · 仅修改 ' + short('、'.join(assignment['scope']), 160)
                            + ' · 共享契约 ' + (','.join(assignment['contracts']) or '无'))
        path, _, data = pointer(root, key)
        previous, issues = records(root, key, data, level == 'history')
        core.extend(issues[:2])
        last = previous[0][2] if previous else {}
        action = data.get('下一步') or last.get('下一步')
        if not action and focus(read(root, FOCUS)) == key:
            line = read(root, FOCUS).split('<!-- ACTION -->')[1].split('<!-- DONE -->')[0].strip()
            if not (set(re.findall(r'(?<![A-Za-z0-9_-])T-[0-9]{3,}(?![A-Za-z0-9_-])', line)) - {key}):
                action = line
        core.append('下一步线索：' + short(action or task[8], 200))
        if data:
            core.append('恢复索引：' + path)
        if previous:
            core.append('最近交接：' + previous[0][1] + '\n' + '\n'.join(
                k + '：' + short(last[k], 144) for k in (
                    '验收结论', '实际结果', '风险', '同步情况', '改动', '涉及文件', '验证方式', '基线') if k in last))
        else:
            core.append('尚未找到本任务的脚本交接。请核对看板、原文及 Git 现场。')
        links = [x for x in table(read(root, TRACE), COLUMNS) if x[2] == key]
        gates = required(policy(root), key, links)
        if gates:
            core.append('必需执行关卡：' + ', '.join(gates))
        tests = recent_tests(root, key, 5 if level == 'history' else 1)
        if tests:
            core.append('近期执行记录（未复核，仍须检查覆盖和时效）\n' + '\n'.join(tests))
        if level != 'core':
            ids = list(split(task[6]))
            for link in links:
                for i in (0, 1, 4, 5, 6):
                    ids.extend(split(link[i]))
                related.append(' / '.join(h + ' ' + v for h, v in zip(COLUMNS, link) if v != '-'))
            known = {k: f for k, _, f in table(read(root, REGISTER), REG)}
            for i in dict.fromkeys(ids):
                doc = known[i]
                related.append(f'- {i} → {doc}')
                docs.append(f'### {i} 节选 · {doc}\n\n' + excerpt(root, doc, i))
            if level == 'history':
                for stamp, name, row in previous[1:11]:
                    history.append(f"- {name} · {stamp.isoformat()} · {row.get('验收结论', '未说明')}"
                                   f"\n  {short(row.get('改动', ''), 110)} → {short(row.get('下一步', ''), 100)}")
                if len(previous) > 11:
                    history.append(f'还有 {len(previous)-11} 条旧交接，请按任务号检索 ai/sessions/。')
                match = re.compile(r'(?<![A-Za-z0-9_-])(?:' + '|'.join(map(re.escape, [key, *ids])) + r')(?![A-Za-z0-9_-])')
                for path in ('ai/DECISIONS.md', 'ai/KNOWN_ISSUES.md', 'ai/MEMORY.md', 'ai/ASSUMPTIONS.md'):
                    history.extend('- ' + path + ' · ' + short(x, 210) for x in read(root, path).splitlines() if match.search(x))
                if not history:
                    history.append('没有更早的脚本交接或匹配编号的记录。')
    core.append('进度 ' + summary['完成率'] + ' · 可开始 ' + ('、'.join(summary['可开始'][:8]) or '无')
                + ' · 阻塞 ' + ('、'.join(summary['阻塞'][:8]) or '无'))
    core.append(f"项目目标：{short(project['description'], 200)}\n回复用{ai['response_language']}，注释用{ai['comment_language']}。"
                '按 project.yaml 的开关维护文档、进度和交接。')
    from knowledge import add_task_context
    related_memory = add_task_context(root, key, level)
    if related_memory:
        core.extend(related_memory)
    if warnings:
        matches = [] if level == 'core' else [w for w in warnings if key in w or not re.search(r'T-[0-9]{3,}', w)]
        core.append(f"全项目有 {len(warnings)} 条提醒，详见 check。" + short('；'.join(matches[:3]), 250))
    if level != 'core':
        related.extend('- standards/' + x + '/README.md' for x in conf['technology']['standards'])
        core.extend(['## 定向阅读', *related])
    if history:
        core.extend(['## 同任务历史与决策线索', *history])
    core.extend(['## 保护范围节选 · ai/DO_NOT_CHANGE.md', short(read(root, 'ai/DO_NOT_CHANGE.md').strip(), 600), *docs])
    result = '\n\n'.join(core)
    if len(result) >= limit:
        tail = '\n\n（已截断，请按编号和原路径补读，或提高 --limit。）'
        result = result[:limit - 1 - len(tail)] + tail
    return result
