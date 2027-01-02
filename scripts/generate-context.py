"""生成限长恢复摘要。不调用模型，不提交，不覆盖已有输出。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, load, read, validate, table, safe, BOARD, HEAD
from memory import build


def main():
    p = cli(__doc__)
    p.add_argument('--task', help='指定任务，否则恢复进行中、待验收或可开始的任务')
    p.add_argument('--limit', type=int, help='字符预算，1000 至 30000')
    p.add_argument('--output', help='生成新的相对路径 Markdown 文件，仅限 ai/archive/ 下')
    levels = {'core': 'core', 'task': 'task', 'history': 'history', 'L1': 'core', 'L2': 'task', 'L3': 'history'}
    p.add_argument('--level', choices=list(levels), default='task', help='现场、关联设计、附带历史')
    a = p.parse_args()
    r = a.root.resolve()
    conf = load(r)
    errs, warns, _ = validate(r)
    if errs:
        raise ValueError('结构错误，请先修复：' + '；'.join(errs))
    rows = table(read(r, BOARD), HEAD)
    limit = conf['ai']['context_chars'] if a.limit is None else a.limit
    if not 1000 <= limit <= 30000:
        raise ValueError('预算需在 1000 至 30000 范围')
    from product import summary
    info = summary(r)
    banner = ''
    if info['status'] != 'inactive':
        banner = f"产品审核 v{info['revision']} · {info['status']}　{info['message']}\n"
        if info['status'] == 'ready':
            banner += f"核对 docs/00-project/product/v{info['revision']:03}/TRACE.md，按看板依赖和授权范围开发。\n"
    from design import progress
    design = progress(r, info)
    if design['active'] or design['blocked']:
        banner += '设计进度 ' + design['version'] + ' · ' + design['advice'] + '\n'
        for stage in design['stages'][:5]:
            if stage['evidence']:
                banner += stage['title'] + ' · ' + stage['label'] + ' · ' + stage['evidence'][0] + '\n'
        if info.get('pending'):
            banner += '另有待审稿，请用 product diff 对照。不要把候选当成生效版。\n'
    if info['status'] in ('inactive', 'ready') and not design['blocked']:
        out = (banner + build(r, conf, rows, a.task, levels[a.level], limit, warns))[:limit]
    else:
        out = (banner + '暂不开发。先用 python aikit.py product status 和 product progress 核对当前版本。打开 dashboard 进入 AI 产品经理。')[:limit]
    if a.output:
        if not a.output.startswith('ai/archive/') or not a.output.endswith('.md'):
            raise ValueError('请用 ai/archive/ 下的新 .md 文件')
        dest = safe(r, a.output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('x', encoding='utf-8', newline='\n') as fh:
            fh.write(out + '\n')
        print('已生成 ' + a.output)
    else:
        print(out)


if __name__ == '__main__':
    entry(main)
