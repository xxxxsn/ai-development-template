"""核对配置、看板、进度证据、焦点和需求关联。"""
import sys
sys.dont_write_bytecode = True
from kit import cli, entry, validate, dump

def main():
    p = cli(__doc__)
    p.add_argument('--json', action='store_true', help='输出机器可读的中文 JSON')
    p.add_argument('--strict', action='store_true', help='有提醒也返回 1')
    a = p.parse_args()
    errors, warnings, meta = validate(a.root.resolve())
    from product import summary
    s = summary(a.root.resolve())
    if s['status'] in ('invalid', 'stale'):
        errors.append(s['message'])
    if s['status'] in ('draft', 'approved'):
        warnings.append(s['message'])
    from design import progress
    design = progress(a.root.resolve(), s)
    if s['status'] not in ('invalid', 'stale') and design['issues']:
        warnings.extend(design['issues'])
    if s.get('pending', {}).get('status') == 'stale':
        warnings.append('待审稿资料有变化，检查 product diff。当前生效版不变。')
    result = {'概览': meta, '错误': errors, '提醒': warnings}
    if a.json:
        print(dump(result))
    else:
        print(' / '.join((str(k) + ' ' + str(v) for k, v in meta.items())))
        for x in errors:
            print('错误：' + x)
        for x in warnings:
            print('提醒：' + x)
        print('结构检查结束，错误 %d 项，提醒 %d 项。功能正确性须另行验证。' % (len(errors), len(warnings)))
    return int(bool(errors or (a.strict and warnings)))

if __name__ == '__main__':
    entry(main)
