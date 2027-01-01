"""预览或更新一个任务。完成需要已有证据。"""
import sys
sys.dont_write_bytecode = True
import re
from memory import remember
from kit import cli, entry, read, validate, table, grid, focus, clean, commit_files, ensure_workspace, replace_grid, TODAY, BOARD, HEAD, FOCUS, HANDOFF, STATES

def main():
    p = cli(__doc__)
    p.add_argument('task', help='任务号，例如 T-001')
    p.add_argument('--state', choices=STATES, required=True, help='新状态')
    for flag, tip in [('owner', '负责人'), ('note', '说明或阻塞原因'), ('evidence', '验收记录相对路径'), ('next', '下一动作'), ('focus', '更新后的焦点，任务号或无')]:
        p.add_argument('--' + flag, help=tip)
    p.add_argument('--apply', action='store_true', help='实际写入')
    a = p.parse_args()
    r = a.root.resolve()
    ensure_workspace(r)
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
    errors, _, _ = validate(r, edits)
    if errors:
        raise ValueError('；'.join(errors))
    print(grid(HEAD, [row]) + '\n更新后焦点：' + nextkey + '，下一步：' + a.next)
    if a.apply:
        commit_files(r, edits, old)
        print('已更新看板、焦点和交接动作。请核对详细现场，必要时再执行 save-handoff.py。')
    else:
        print('仅预览，添加 --apply 写入。')

if __name__ == '__main__':
    entry(main)
