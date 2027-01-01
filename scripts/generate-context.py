"""生成限长恢复摘要，不调用模型，不提交，不覆盖已有输出。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, load, read, validate, table, grid, focus, stats, safe, split, TODAY, BOARD, HEAD, FOCUS, HANDOFF, TRACE, COLUMNS, REGISTER, REG

def main():
    p = cli(__doc__)
    p.add_argument('--task', help='指定任务，默认取当前焦点')
    p.add_argument('--limit', type=int, help='字符预算，1000 至 30000')
    p.add_argument('--output', help='生成新的相对路径 Markdown 文件，仅限 ai/archive/ 下')
    a = p.parse_args()
    r = a.root.resolve()
    conf = load(r)
    errs, warns, _ = validate(r)
    if errs:
        raise ValueError('结构错误，请先修复：' + '；'.join(errs))
    rows = table(read(r, BOARD), HEAD)
    key = a.task or focus(read(r, FOCUS))
    task = next((x for x in rows if x[0] == key), None)
    if not task and key != '无':
        raise ValueError('找不到任务 ' + key)
    summary = stats(rows)
    limit = conf['ai']['context_chars'] if a.limit is None else a.limit
    if not 1000 <= limit <= 30000:
        raise ValueError('预算需在 1000 至 30000 范围')
    # 优先保留任务、依赖、定向阅读路径，再按预算截取现场。
    core = [f"# {conf['project']['name']} · 恢复摘要", '生成于 ' + TODAY() + '。这是快照，使用前核对最新看板、分支与代码。', '目标任务：' + key, '完成率 ' + summary['完成率'] + '，下一候选 ' + (', '.join(summary['可开始'][:8]) or '无'), '先读 AGENTS.md 和 ai/HANDOFF.md。禁止根据摘要推定已验证、已授权或已同步。']
    paths = []
    ids = set()
    if task:
        core.append(grid(HEAD, [task]))
        ids.update(split(task[6]))
        tr = [x for x in table(read(r, TRACE), COLUMNS) if x[2] == key]
        for x in tr:
            for n in [0, 1, 4, 5, 6]:
                ids.update(split(x[n]))
            paths.extend(split(x[3]) + split(x[7]))
        if tr:
            core.append(grid(COLUMNS, tr))
    paths.extend((f for k, n, f in table(read(r, REGISTER), REG) if k in ids))
    paths.extend(('standards/' + x + '/README.md' for x in conf['technology']['standards']))
    core.append('## 定向阅读\n\n' + '\n'.join(('- ' + x for x in dict.fromkeys(paths))))
    if warns:
        core.append('核对提醒：' + '；'.join(warns[:3]))
    for path, n in [(HANDOFF, 1200), (FOCUS, 600), ('ai/PROJECT_CONTEXT.md', 850), ('ai/DO_NOT_CHANGE.md', 650), ('ai/KNOWN_ISSUES.md', 600)]:
        v = read(r, path).strip()
        core.append('## 摘自 ' + path + '\n\n' + v[:n] + ('…（仅节选）' if len(v) > n else ''))
    out = '\n\n'.join(core)
    if len(out) >= limit:
        tail = '\n\n（已截断，请按原路径补读。）'
        out = out[:limit - len(tail) - 1] + tail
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
