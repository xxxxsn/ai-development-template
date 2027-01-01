"""将真实工作结果写为会话记录，同步交接现场。不能替代实际测试。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, read, validate, table, safe, split, clean, commit_files, ensure_workspace, TODAY, MISSING, BOARD, HEAD, HANDOFF
import uuid
from kit import invalid_pass
from memory import remember

def main():
    p = cli(__doc__)
    for k, v in [('task', '任务号'), ('summary', '本次改动与原因'), ('files', '相关相对路径，多个用逗号分隔'), ('check', '执行命令或核验方式'), ('result', '真实结果摘要'), ('next', '下一动作'), ('base', '分支和起始提交，或未建仓说明')]:
        p.add_argument('--' + k, required=True, help=v)
    p.add_argument('--verdict', choices=['通过', '失败', '阻塞', '未执行'], required=True, help='实际结论')
    p.add_argument('--sync', default='同步状态未核对，不能假定另一台机器可见', help='明确未同步内容')
    p.add_argument('--risk', default='未评估其他风险', help='风险与遗漏')
    p.add_argument('--isolated', action='store_true', help='只写本任务的会话及索引，不改全局交接')
    p.add_argument('--owner', help='隔离交接必须与任务认领人一致')
    p.add_argument('--apply', action='store_true', help='实际写入')
    a = p.parse_args()
    r = a.root.resolve()
    ensure_workspace(r)
    errors, _, _ = validate(r)
    if errors:
        raise ValueError('；'.join(errors))
    row = next((x for x in table(read(r, BOARD), HEAD) if x[0] == a.task), None)
    if not row:
        raise ValueError('未知任务')
    if a.isolated:
        from team import assignments, check_owner, in_scope
        claim = check_owner(assignments(r), a.task, a.owner)
        if any(not in_scope(path, claim['scope'], exact=True) for path in split(a.files)):
            raise ValueError('隔离交接引用的文件超出了认领边界')
    elif a.owner:
        raise ValueError('--owner 仅配合 --isolated 使用')
    for name, v in vars(a).items():
        if isinstance(v, str):
            clean(v, name, 1000)
            if name in ('result', 'check', 'summary', 'next') and v.strip() in MISSING:
                raise ValueError('不接受占位：' + name)
    if a.verdict == '通过' and invalid_pass(a.check, a.result):
        raise ValueError('通过记录含矛盾结果、未执行或占位符')
    if a.verdict == '通过' and (any((t.startswith('未执行') or len(t.strip()) < 2 for t in (a.result, a.check))) or any(('〈' in t for t in (a.result, a.check, a.summary)))):
        raise ValueError('未执行、占位或过短的证据不能写为通过')
    for path in split(a.files):
        base = r.parent if a.isolated and r.name == '.ai-kit' else r
        if not safe(base, path).exists():
            raise ValueError('路径不存在：' + path + '。已删除路径请在摘要说明')
    when = TODAY()
    name = 'ai/sessions/' + when[:10] + '-' + a.task + '-' + uuid.uuid4().hex[:8] + '.md'
    body = f"""# {a.task} · {row[2]}

记录时间：{when}

基线：{a.base}

验收编号：{row[6]}

改动：{a.summary}

涉及文件：{a.files}

验证方式：{a.check}

实际结果：{a.result}

验收结论：{a.verdict}

风险：{a.risk}

同步情况：{a.sync}

下一步：{a.next}
"""
    if a.isolated:
        body += "\n交接类型：任务隔离\n\n文件基准：业务根\n"
    current = read(r, HANDOFF)
    if current.count('<!-- SESSION -->') != 1 or current.count('<!-- ENDSESSION -->') != 1:
        raise ValueError('交接文件缺少 SESSION 标记')
    msg = f'最近记录：{name}\n\n{a.task}\u3000{a.summary}\n\n核验：{a.verdict}，{a.result}\n\n未决：{a.risk}\n\n同步：{a.sync}\n\n建议动作：{a.next}'
    updated = current.split('<!-- SESSION -->')[0] + '<!-- SESSION -->\n' + msg + '\n<!-- ENDSESSION -->' + current.split('<!-- ENDSESSION -->')[1]
    print(body)
    if a.apply:
        edits = {name: body, HANDOFF: updated}
        old = {name: None, HANDOFF: current}
        if a.isolated:
            edits.pop(HANDOFF)
            old.pop(HANDOFF)
        remember(r, edits, old, a.task, a.next, name)
        commit_files(r, edits, old)
        print('记录路径：' + name + '\n未更改任务状态；仅在全部验收通过后用 update-task.py 关联证据。')
    else:
        print('仅预览，添加 --apply 写入。')

if __name__ == '__main__':
    entry(main)
