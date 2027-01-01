"""从唯一任务看板计算任务数量与候选项。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, read, table, BOARD, HEAD, stats, dump, validate

def main():
    p = cli(__doc__)
    p.add_argument('--json', action='store_true', help='中文 JSON')
    a = p.parse_args()
    r = a.root.resolve()
    errors, warnings, _ = validate(r)
    if errors:
        print(dump({'错误': errors, '说明': '修复后再统计'}))
        return 1
    rows = table(read(r, BOARD), HEAD)
    result = {'总览': stats(rows)}
    result['按阶段'] = {}
    for x in dict.fromkeys((z[1] for z in rows)):
        sub = [v for v in rows if v[1] == x]
        data = stats(sub)
        data['可开始'] = [k for k in result['总览']['可开始'] if k in {z[0] for z in sub}]
        result['按阶段'][x] = data
    if a.json:
        print(dump(result))
        return
    for label, d in [('总览', result['总览']), *result['按阶段'].items()]:
        print(label + '\u3000' + d['完成率'] + '\u3000' + ' / '.join((s + ' ' + str(n) for s, n in d['状态'].items())))
    print('依赖已满足：' + ('、'.join(result['总览']['可开始']) or '无'))
    print('按有效任务数等权，排除已取消；不代表工时、覆盖率或代码已被审计。')

if __name__ == '__main__':
    entry(main)
