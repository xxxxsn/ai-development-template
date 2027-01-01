"""普通任务和并行协作共用一套任务状态与证据校验。"""
import re
from memory import remember
from kit import (read, validate, table, grid, focus, clean, commit_files, ensure_workspace,
                 replace_grid, TODAY, BOARD, HEAD, FOCUS, HANDOFF, safe)


def change(a, assignment=None):
    r = a.root.resolve()
    ensure_workspace(r)
    if a.state in ('进行中', '待验收', '已完成'):
        from product import guard
        guard(r, a.task)
    old = {p: read(r, p) for p in (BOARD, FOCUS, HANDOFF)}
    rows = table(old[BOARD], HEAD)
    row = next((v for v in rows if v[0] == a.task), None)
    if not row:
        raise ValueError('先在看板登记任务和验收编号')
    prev = row[4]
    # 把可逆状态和重开路径写明，禁止跳过待验收。
    allowed = {'未开始': ['进行中', '阻塞', '已取消'], '进行中': ['待验收', '阻塞', '已取消'], '待验收': ['已完成', '进行中', '阻塞'], '已完成': ['进行中'], '阻塞': ['进行中', '未开始', '已取消'], '已取消': ['未开始']}
    if a.state != prev and a.state not in allowed[prev]:
        raise ValueError('不允许直接从' + prev + '跳到' + a.state)
    if a.state in ('阻塞', '已取消') or (prev in ('已完成', '已取消') and a.state != prev):
        if not a.note:
            raise ValueError('请用 --note 记录原因')
    if a.state == '已完成' and (not a.evidence):
        raise ValueError('需要 --evidence 指向已存在的通过记录')
    if not a.next:
        raise ValueError('请用 --next 写明下一动作，可写明确的结束条件')
    row[4] = a.state
    if prev == '已完成' and a.state != '已完成':
        row[7] = '-'
    for idx, v in [(5, a.owner), (7, a.evidence), (8, a.note)]:
        if v is not None:
            row[idx] = clean(v)
    nextkey = a.focus or (a.task if a.state not in ('已完成', '已取消') else next((x[0] for x in rows if x[4] == '进行中'), '无'))
    edits = {BOARD: replace_grid(old[BOARD], HEAD, rows)}
    for path in [FOCUS, HANDOFF]:
        focus(old[path])
        text = re.sub('^当前任务：.*$', lambda _: '当前任务：' + nextkey, old[path], flags=re.M)
        detail = f'{TODAY()}\u3000{a.task} 从 {prev} 调整为 {a.state}。下一步：{clean(a.next)}'
        if text.count('<!-- ACTION -->') != 1 or text.count('<!-- DONE -->') != 1:
            raise ValueError('缺少 ACTION / DONE 标记：' + path)
        edits[path] = text.split('<!-- ACTION -->')[0] + '<!-- ACTION -->\n' + detail + '\n<!-- DONE -->' + text.split('<!-- DONE -->')[1]
    remember(r, edits, old, a.task, a.next)
    if assignment is not None:
        from team import register
        register(r, row, assignment, edits, old)
    elif safe(r, 'ai/team.json').is_file():
        from team import close_if_done
        close_if_done(r, row, edits, old)
    errors, _, _ = validate(r, edits)
    if errors:
        raise ValueError('；'.join(errors))
    print(grid(HEAD, [row]) + '\n更新后焦点：' + nextkey + '，下一步：' + a.next)
    if a.apply:
        commit_files(r, edits, old)
        print('已更新看板、焦点和交接动作。请核对详细现场，必要时再执行 save-handoff.py。')
    else:
        print('仅预览，添加 --apply 写入。')
