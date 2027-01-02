"""读取协作资料并生成本机只读面板。浏览器不执行用户项目里的原型或 Markdown。"""
import sys
sys.dont_write_bytecode = True
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import secrets
import threading
import webbrowser

from kit import (BOARD, FOCUS, HEAD, REGISTER, REG, ROOT, TODAY, cli, entry, linklike,
                 load, read, safe, stats, table, validate, focus)
from knowledge import records
from memory import choose_task, pointer
from impact import build_report, plain
from scan import scan_project
from doctor import LABELS, git_report, inventory
from team import assignments, business
from upgrade import RELEASE
from product import summary
import product_prompts
from prompt_center import embed

MASK = re.compile(r'(?i)(?:gh[pousr]_|github_pat_|glpat-|sk-|xox[baprs]-)[a-zA-Z0-9_-]{10,}|'
                  r'(?:bearer\s+|(?:password|token|secret|api[_-]?key|密码|密钥|口令)\s*[=:：]\s*)\S+|'
                  r'(?:https?|ssh)://\S+|\S+@\S+\.\S+')
LIMIT = 300


def public(value):
    if isinstance(value, dict):
        return {public(k): public(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [public(v) for v in value]
    if isinstance(value, str):
        return MASK.sub('〔已隐藏〕', value[:550])
    return value


def notes(root, directory, path_collector=False):
    """只读当前协作目录中的指定索引，拒绝外链、硬链接和非预期文件名。"""
    target = safe(root, directory)
    count = 0
    for folder, dirs, files in os.walk(target):
        parent = Path(folder)
        dirs[:] = sorted(x for x in dirs if not x.startswith('.') and not linklike(parent / x))
        for name in sorted(files):
            if name.startswith('.') or not name.endswith('.md') or name == 'README.md' and not path_collector:
                continue
            rel = (parent / name).relative_to(root).as_posix()
            if not plain(rel):
                continue
            try:
                file = safe(root, rel)
                if not file.is_file() or file.stat().st_nlink != 1:
                    continue
                with file.open('r', encoding='utf-8-sig') as f:
                    excerpt = f.read(2400)
            except (ValueError, OSError):
                continue
            yield rel, excerpt
            count += 1
            if count > LIMIT:
                return


def history(root):
    out = []
    for name, body in notes(root, 'ai/sessions'):
        header = re.match(r'^# (T-\d+) ·', body)
        if not header:
            continue
        def field(label):
            found = re.search('^' + label + '：(.+)$', body, re.M)
            return found[1][:160] if found else ''
        times = re.findall(r'^\| [a-z][\w-]* \| ([0-9T:+.-]{19,35}) \|', body, re.M)
        when = field('记录时间') or (times[-1] if times else '')
        try:
            stamp = datetime.fromisoformat(when).timestamp()
        except (ValueError, OSError, OverflowError):
            stamp = 0
        out.append({'id': header[1], 'file': name, 'date': when, 'sort': stamp,
                    'type': '执行记录' if '-verify-' in name else '交接',
                    'verdict': field('验收结论'), 'result': field('实际结果'),
                    'summary': field('改动'), 'next': field('下一步')})
    return sorted(out, key=lambda x: x['sort'], reverse=True)


def model(root):
    conf = load(root)
    project = business(root)
    errors, warnings = [], []
    try:
        es, ws, _ = validate(root)
        errors.extend(es)
        warnings.extend(ws)
    except (ValueError, OSError, KeyError, RecursionError):
        errors.append('协作资料不完整，执行 check 核实引用和格式。')
    tasks, docs, mem, claims = [], [], [], {}
    rows, focus_id, next_id = [], '无', '无'
    try:
        rows = table(read(root, BOARD), HEAD)
        focus_id = focus(read(root, FOCUS))
        selected, _ = choose_task(root, rows, None)
        next_id = selected[0] if selected else '无'
        for row in rows:
            try:
                action = pointer(root, row[0])[2].get('下一步')
            except (ValueError, OSError):
                action = None
            tasks.append(dict(zip(HEAD, row), action=action or row[8]))
        for id_, name, path in table(read(root, REGISTER), REG):
            docs.append([id_, name, path])
    except (ValueError, OSError, KeyError):
        errors.append('无法完整读取看板、焦点或文档登记簿。')
    try:
        mem = list(records(root))
        claims = assignments(root)
    except (ValueError, OSError):
        errors.append('长期记忆或认领文件读取失败，请核对格式。')
    # 不向浏览器发送配置原文、脚本、项目源码、环境变量值、仓库地址或命令日志。
    trace = build_report(root)
    for err in trace['错误']:
        if err not in errors:
            errors.append(err)
    scan = scan_project(root)
    env, critical, absent = inventory(project, root, warnings, errors)
    git = git_report(project, critical, absent, None, False, warnings, errors)
    git['label'] = LABELS[git['state']]
    pages = [[name, next((x.lstrip('# ').strip() for x in body.splitlines() if x.startswith('#')), name)]
             for name, body in notes(root, 'docs', True)]
    sessions = history(root)
    if max(len(sessions), len(pages), len(mem)) > LIMIT:
        warnings.append('目录、会话或记忆条目超过面板采集上限，各类最多展示 300 条，请同时核对原目录。')
    review = summary(root)
    if review['status'] not in ('inactive', 'ready'):
        (errors if review['status'] in ('stale', 'invalid') else warnings).append(review['message'])
    from design import progress
    from resume import build
    design = progress(root, review)
    data = public({
        'design': design, 'product': review, 'project': conf['project'], 'stack': conf['technology']['standards'],
        'switches': {k: v for k, v in {**conf['ai'], **conf['development']}.items() if isinstance(v, bool)},
        'release': RELEASE, 'time': TODAY(), 'focus': focus_id, 'next': next_id, 'tasks': tasks,
        'stats': stats(rows), 'stages': {s: stats([x for x in rows if x[1] == s]) for s in dict.fromkeys(x[1] for x in rows)},
        'trace': trace['链路'], 'gaps': trace['缺口'], 'checks': trace['建议补验'],
        'scan': {k: scan.get(k) for k in ('stats', 'stacks', 'languages', 'frameworks', 'managers',
                                         'risks', 'suggestions', 'uncertainties', 'apis', 'tables', 'pages')},
        'docs': docs, 'pages': pages[:LIMIT], 'history': sessions[:LIMIT], 'memory': mem[:LIMIT],
        'claims': claims, 'env': env, 'git': git, 'errors': list(dict.fromkeys(errors)),
        'warnings': list(dict.fromkeys(warnings + trace['提醒'])),
        'mother': (root / 'scripts/distribution.json').exists(),
    })
    # 基于已脱敏的项目字段生成固定指令，避免将整段提示词按 550 字截断。
    data['resume'] = build(data)
    return data


def render(root, live):
    data = model(root)
    data['live'] = live
    # 固定的发行正文不走项目字段的 550 字脱敏摘要。仍经下方 JSON 转义。
    data.update(product_prompts.payload())
    encoded = product_prompts.script_json(data)
    html = read(ROOT, 'scripts/dashboard.html')
    if html.count('/*AIKIT_PAYLOAD*/') != 1:
        raise ValueError('面板模板不完整')
    # 只加载本工具随附的 UI。绝不将 --root 下任意原型、脚本或审批正文嵌入工作台。
    ui = embed() + '\n' + product_prompts.panel()
    return html.replace('</body>', ui + '\n</body>').replace('/*AIKIT_PAYLOAD*/', encoded, 1).encode('utf-8')


def serve(root, port, open_browser):
    token = '/' + secrets.token_urlsafe(24) + '/'
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if (self.path != token or self.headers.get('Host') != address or
                    self.headers.get('Sec-Fetch-Site') not in (None, 'none', 'same-origin')):
                self.send_error(404)
                return
            if not lock.acquire(blocking=False):
                self.send_error(503, 'Busy')
                return
            try:
                try:
                    page = render(root, True)
                except (ValueError, OSError, RecursionError, KeyError):
                    self.send_error(500, 'Run aikit.py check')
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Frame-Options', 'DENY')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('Content-Length', str(len(page)))
                self.end_headers()
                self.wfile.write(page)
            finally:
                lock.release()
    if not 0 <= port <= 65535:
        raise ValueError('端口范围为 0 至 65535')
    load(root)
    with ThreadingHTTPServer(('127.0.0.1', port), Handler) as server:
        address = '127.0.0.1:' + str(server.server_port)
        url = 'http://' + address + token
        print('仅本机可见，按 Ctrl+C 结束。请勿分享本机网址。\n' + url, flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print('面板已关闭。')


def output_path(destination, root):
    """两种离线导出都只能在工程和工具外部创建新文件，不替换已有输出。"""
    path = Path(os.path.abspath(destination.expanduser()))
    if (path.suffix.lower() != '.html' or path.is_relative_to(business(root)) or path.is_relative_to(business(ROOT))
            or any(linklike(p) for p in (path, *path.parents)) or not path.parent.is_dir() or path.exists()):
        raise ValueError('请用项目和工具目录之外、已有物理目录下未占用的 .html 路径')
    return path


def main():
    p = cli(__doc__)
    p.add_argument('--port', type=int, default=0, help='本机端口，默认自动分配')
    p.add_argument('--no-open', action='store_true', help='仅打印地址，不启动浏览器')
    p.add_argument('--output', type=Path, help='仅在工程外新建离线 HTML，不启动服务')
    a = p.parse_args()
    root = a.root.resolve()
    if a.output is None:
        return serve(root, a.port, not a.no_open)
    if a.port:
        p.error('离线模式无端口')
    path = output_path(a.output, root)
    html = render(root, False)
    with path.open('xb') as output:
        output.write(html)
    print('已生成本地离线快照。可能含内部资料，请勿直接公开。')


if __name__ == '__main__':
    entry(main)
