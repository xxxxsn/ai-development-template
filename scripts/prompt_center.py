"""40 个中文场景。命令行和离线面板共用发行索引，绝不执行提示词。"""
import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import re

from kit import ROOT, cli, entry, pairs, safe, workspace

MARK = '/*AIKIT_PROMPT_CATALOG*/'
COUNT = 40
MAX_SOURCE = 65536
DESIGN = range(19, 26)
CHECK = ('先核对项目入口、当前工作区和最新产品状态。若启用了产品审核且尚未放行，'
         '只做规划、设计与原型评审，不写业务代码、不提交、不推送，不替用户批准。')


def asset(name, limit):
    """只取当前可信工具自身的资源。--root 指向别处时不从该项目捞取任意正文。"""
    p = safe(ROOT, name)
    if not p.is_file() or p.stat().st_nlink != 1 or p.stat().st_size > limit:
        raise ValueError('提示词资源不是预期大小的独立文件，请核对 ' + name)
    return p.read_text(encoding='utf-8-sig')


def catalog():
    rows = json.loads(asset('scripts/prompt_catalog.json', 512 * 1024), object_pairs_hook=pairs)
    if not isinstance(rows, list) or len(rows) != COUNT:
        raise ValueError('内置提示词目录数量异常')
    for expected, row in enumerate(rows, 1):
        if not isinstance(row, dict) or type(row.get('id')) is not int or row['id'] != expected:
            raise ValueError('提示词编号缺失或次序错误')
        fields, steps = row.get('fields'), row.get('steps')
        if (any(not isinstance(row.get(k), str) or not row[k].strip()
                for k in ('title', 'desc', 'keywords', 'short', 'out', 'path', 'sha256'))
                or not isinstance(fields, list) or not isinstance(steps, list) or not steps
                or any(not isinstance(s, str) or not s for s in steps)
                or any(not isinstance(f, list) or len(f) != 3 or type(f[2]) is not bool
                       or not all(isinstance(k, str) and k for k in f[:2])
                       or f[0] in ('__proto__', 'constructor', 'prototype') for f in fields)
                or not re.fullmatch(fr'prompts/{expected:02d}-[^/\\]+\.md', row['path'])):
            raise ValueError(f'场景 {expected:02d} 模板结构错误')
        # 允许旧工程保留自己的 Markdown。禁止把用户在原文里补的私有说明导出到网页。
        row.pop('raw', None)
        row.pop('full', None)
        try:
            raw = asset(row['path'], MAX_SOURCE)
        except (ValueError, OSError):
            continue
        if hashlib.sha256(raw.encode()).hexdigest() != row['sha256']:
            continue
        parts = re.findall(r'^```text\n(.*?)\n```$', raw, re.M | re.S)
        if len(parts) != 2 or parts[1] != row['short']:
            raise ValueError('提示词代码块与索引不一致，请核对 ' + row['path'])
        row.update(raw=raw, full=parts[0])
    return rows


def embed():
    """注入时转义脚本边界。模板正文和项目名等不可信内容在浏览器中按文本呈现。"""
    template = asset('scripts/prompt_center.html', 512 * 1024)
    if template.count(MARK) != 1:
        raise ValueError('提示词面板模板不完整')
    encoded = json.dumps(catalog(), ensure_ascii=False, separators=(',', ':'))
    encoded = encoded.replace('<', r'\u003c').replace('>', r'\u003e').replace('&', r'\u0026')
    return template.replace(MARK, encoded)


def show(row, status, short=False):
    """展示可读模板。真实授权只在面板中核对每个必填项后自行决定。"""
    num = row['id']
    if status not in ('inactive', 'ready') and num not in DESIGN:
        return ('当前产品尚未放行。请先用 python aikit.py product status 核对修订与确认记录，再查看 product progress 的依据与未决问题。\n'
                f'仅围绕“{row["title"]}”分析需求、前置条件、风险和待确认问题，'
                '给出供产品经理评审的计划。不执行开发、提交、部署或其他操作，不代替用户批准。')
    if num in (17, 18):
        intent = '提交和同步' if num == 17 else '新电脑首次克隆'
        text = f'仅做本地只读的{intent}预检。本次无执行授权。不要联网、改文件、使用凭据或联系远端。'
        if not short:
            text += '\n' + '\n'.join(f'{i}. {v}' for i, v in enumerate(row['steps'], 1))
    elif short:
        text = ('只读评估需求变更【需求】及其影响，禁止写入或实施。' if num == 7
                else row['short'])
    elif row.get('full'):
        text = row['full']
    else:
        raise ValueError('原文不可用或与发行版不同。请在本地检查 ' + row['path'] + '，或用 --short 查看发行短句。')
    if num == 7:
        text = text.replace('【只评估或已确认并实施】', '只评估')
    if num == 38:
        text += '\n如未指定目标版本，本轮只评估，不直接升级。'
    return CHECK + '\n' + text


def main():
    parser = cli('按编号检索开发场景，仅展示文字，不调用 AI 或操作项目。')
    subs = parser.add_subparsers(dest='action', required=True)
    listing = subs.add_parser('list', allow_abbrev=False, help='列出场景，支持关键词、编号或别名')
    listing.add_argument('--query', default='', help='搜索一个或多个词，如“换电脑”')
    item = subs.add_parser('show', allow_abbrev=False, help='显示指定场景模板，使用前替换占位符')
    item.add_argument('number', help='场景编号 01 至 40')
    item.add_argument('--short', action='store_true', help='显示日常简短版')
    for child in (listing, item):
        child.add_argument('--root', type=workspace, default=argparse.SUPPRESS, help='指定协作根或业务根')
    args = parser.parse_args()
    rows = catalog()
    if args.action == 'list':
        words = args.query.strip().lstrip('#').casefold().split()
        for row in rows:
            line = f"{row['id']:02d}  {row['title']}  ·  {row['desc']}"
            content = (line + ' ' + row['keywords']).casefold()
            if all(word in content or word in content.replace(' ', '') for word in words):
                print(line)
        return
    if not re.fullmatch(r'[0-9]{1,2}', args.number) or not 1 <= int(args.number) <= COUNT:
        parser.error('请填入 01 至 40 的场景编号')
    from product import summary
    row = rows[int(args.number) - 1]
    print(f"{row['id']:02d} · {row['title']}　{row['path']}")
    print('请先替换【】中的必填项，再发送给开发工具。模板和示例本身不提供授权。')
    from design import progress
    review = summary(args.root)
    status = 'checking' if progress(args.root, review)['blocked'] else review['status']
    print(show(row, status, args.short))


if __name__ == '__main__':
    entry(main)
