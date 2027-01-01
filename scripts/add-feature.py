"""登记一条独立业务需求，生成设计与验收草稿，关联看板和矩阵。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, read, validate, table, clean, commit_files, ensure_workspace, safe, replace_grid, BOARD, HEAD, TRACE, COLUMNS, REGISTER, REG, MISSING

def main():
    p = cli(__doc__)
    p.add_argument('--id', type=int, required=True, help='统一序号，建议从 4 开始')
    p.add_argument('--title', required=True, help='功能短名称')
    p.add_argument('--goal', required=True, help='用户、场景与目标')
    p.add_argument('--accept', required=True, help='可直接验证的验收标准')
    p.add_argument('--stage', default='P1', help='业务阶段')
    p.add_argument('--depends', default='T-002,T-003', help='前置任务，英文逗号分隔，独立任务填 -')
    p.add_argument('--api', action='store_true', help='创建接口草稿')
    p.add_argument('--db', action='store_true', help='创建数据对象草稿')
    p.add_argument('--prototype', default='-', help='已有原型的协作根相对路径')
    p.add_argument('--apply', action='store_true', help='实际写入')
    a = p.parse_args()
    r = a.root.resolve()
    ensure_workspace(r)
    from product import guard
    guard(r)
    if not 4 <= a.id <= 999999:
        raise ValueError('序号应在4至999999之间')
    for k in ('title', 'goal', 'accept', 'stage', 'depends', 'prototype'):
        clean(getattr(a, k), k)
    if a.title in MISSING or a.goal in MISSING or a.accept in MISSING:
        raise ValueError('标题、目标和验收条件不得留空')
    number = f'{a.id:03}'
    task = 'T-' + number
    before = {k: read(r, k) for k in (BOARD, TRACE, REGISTER)}
    board = table(before[BOARD], HEAD)
    trace = table(before[TRACE], COLUMNS)
    register = table(before[REGISTER], REG)
    if any((x[0] == task for x in board)):
        raise ValueError('任务号已占用 ' + task)
    flags = [('R', '01-product', 'PRD'), ('F', '02-features', 'FEATURE'), ('QA', '10-testing', 'TEST_CASE')]
    if a.api:
        flags.append(('API', '07-api', 'API'))
    if a.db:
        flags.append(('DB', '06-database', 'DATABASE'))
    edits = {}
    for prefix, folder, kind in flags:
        key = f'{prefix}-{number}'
        dest = f'docs/{folder}/{key}.md'
        if safe(r, dest).exists() or any((x[0] == key for x in register)):
            raise ValueError('登记号或文件已存在 ' + key)
        sample = read(r, f'templates/{kind}_TEMPLATE.md').split('\n', 1)[1]
        edits[dest] = f'# {key} {a.title}\n\n关联任务：{task}。目标：{a.goal}\n\n验收约定：{a.accept}\n\n草稿提示：替换下面的占位符，删除不适用示例并说明范围。请勿虚构执行记录。\n' + sample
        before[dest] = None
        register.append([key, a.title, dest])
    board.append([task, a.stage, a.title, a.depends, '未开始', '-', 'QA-' + number, '-', '见追踪矩阵'])
    trace.append(['R-' + number, 'F-' + number, task, a.prototype, 'API-' + number if a.api else '-', 'DB-' + number if a.db else '-', 'QA-' + number, '-', '首次登记'])
    for k, h, rows in [(BOARD, HEAD, board), (TRACE, COLUMNS, trace), (REGISTER, REG, register)]:
        edits[k] = replace_grid(before[k], h, rows)
    errors, warnings, _ = validate(r, edits)
    if errors:
        raise ValueError('；'.join(errors))
    for k in edits:
        print(('新增 ' if before[k] is None else '合并 ') + k)
    for x in warnings:
        print('提醒：' + x)
    if a.apply:
        commit_files(r, edits, before)
        print(task + ' 已登记。尚未开发和验收，请补全设计，并在实现后填写矩阵的实现列。')
    else:
        print('仅预演，追加 --apply 后写入。')

if __name__ == '__main__':
    entry(main)
