"""在独立的新路径生成可运行的文本统计教学项目。默认只预演。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from kit import COLUMNS, TRACE, entry, linklike, read, replace_grid, safe, table

OWNER = '示例开发者'
PROTO = 'docs/03-prototype/reader.html'
TEST = 'tests/test_line_count.py'
APP = 'line_count.py'
SAMPLE = '第一条笔记\n\n   \t\n第二条笔记\n　\n最后一行没有换行'
NEXT = '人工复核原型与样例文件的计数口径，再决定是否完成 T-004。'

PROJECT_README = '''# 离线统计非空行 · 教学项目

本目录由独立演示生成器创建。已运行样例和两项自动测试，尚未完成人工验收。
开发者可从 T-004 恢复场景；T-001 至 T-003 保留初始状态用于对照。

1. 在当前目录运行 `python line_count.py sample.txt`，结果应为 3。
2. 运行 `python -m unittest discover -s tests -v` 复测，查看两项测试的名称与结果。
3. 在浏览器打开 [交互原型](docs/03-prototype/reader.html)，按 [QA-004](docs/10-testing/QA-004.md) 核对。
4. 运行 `python aikit.py dashboard` 查看本机面板，使用 Ctrl+C 关闭。
5. 运行 `python aikit.py impact line_count.py`，观察为何 T-005 也需要复核。

查看[功能规则](docs/02-features/F-004.md)、[任务看板](ai/TASK_BOARD.md)、
[任务交接索引](ai/tasks/T-004/RESUME.md)和[脚本手册](scripts/README.md)。
本练习没有建立 Git 仓库、启动工作树或上传资料。
'''

SOURCE = '''"""使用标准库逐行统计本地 UTF-8 文件中的非空行。"""
import argparse
from pathlib import Path


def count_nonempty(path):
    # utf-8-sig 兼容常见的带文件头文本。只读打开，不改写用户数据。
    with path.open("r", encoding="utf-8-sig") as source:
        return sum(1 for line in source if line.strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="本地 UTF-8 文本路径")
    path = parser.parse_args().file
    try:
        print(count_nonempty(path))
    except (OSError, UnicodeError) as exc:
        parser.error("无法读取 UTF-8 文本，检查文件路径和编码。" + str(exc))


if __name__ == "__main__":
    main()
'''

TESTS = r'''"""只在独立的临时夹具上验证统计函数和文件保护。"""
from pathlib import Path
import tempfile
import unittest

from line_count import count_nonempty


class LineCountTests(unittest.TestCase):
    def test_text_and_whitespace(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '中文 示例.txt'
            original = '甲\r\n\t \r\n　\r\n\r\n 乙 \r\n末行'.encode('utf-8-sig')
            path.write_bytes(original)
            self.assertEqual(count_nonempty(path), 3)
            self.assertEqual(path.read_bytes(), original)

    def test_empty_and_whitespace_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'blank.txt'
            for sample in ('', ' \n\t\n　\n'):
                with self.subTest(contents=sample):
                    path.write_text(sample, encoding='utf-8')
                    self.assertEqual(count_nonempty(path), 0)


if __name__ == '__main__':
    unittest.main()
'''

HTML = r'''<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>行间 · 非空行统计原型</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#193d37;background:#f4f5ee;
font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main{width:min(850px,92vw);margin:6vh auto}header,footer,.bar{display:flex;
align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
header{border-bottom:1px solid #bed0c5;padding-bottom:18px}
header strong{letter-spacing:.18em;font-size:20px}small,footer,p{color:#546b66}
h1{font-size:clamp(30px,5.5vw,46px);margin:34px 0 0;letter-spacing:-.04em}
p{margin:4px 0 28px}section{display:grid;grid-template-columns:2fr 1fr;
overflow:hidden;background:white;border-radius:22px;box-shadow:0 12px 34px #204b3510}
article,aside{padding:26px}textarea{display:block;border:1px solid #cee0d5;
background:#fbfcf9;width:100%;margin-top:16px;font:16px/1.9 monospace;
color:inherit;min-height:250px;border-radius:12px;resize:vertical;padding:14px}
button{border:1px solid #b3cfc3;background:white;padding:7px 12px;
color:inherit;border-radius:8px;cursor:pointer}button:hover{background:#e1f3e7}
aside{background:#164e43;color:#fff;display:flex;flex-direction:column;
justify-content:center;gap:10px}output{color:#dcfa94;font-size:92px;
font-weight:700;line-height:1.2;font-variant-numeric:tabular-nums}
aside small{color:#cee6dc}footer{margin:20px 0;font-size:14px}
@media(max-width:620px){section{grid-template-columns:1fr}article,aside{padding:20px}
aside{flex-direction:row;align-items:center;justify-content:start;flex-wrap:wrap}
output{font-size:52px}aside small{width:100%}}
</style>
<main>
<header><strong>行间</strong><small>本地运行　/　交互原型 F-004</small></header>
<h1>这段文字有几行内容？</h1>
<p>输入或粘贴文本，自动忽略空行以及只含空格、制表符的行。</p>
<section>
<article>
<div class="bar"><label for="text">待统计文本</label>
<div><button id="reset">恢复样例</button> <button id="clear">清空</button></div></div>
<textarea id="text" spellcheck="false" aria-describedby="hint"></textarea>
</article>
<aside><span>非空行</span><output id="total" for="text" aria-live="polite"></output>
<small id="hint">最后一行即使没有换行符，只要有内容也计入。</small></aside>
</section>
<footer><span>文本只在本页计算，不会上传或保存。</span><span>正式实现为 Python 命令行。</span></footer>
</main>
<script>
const field=document.querySelector('#text'), total=document.querySelector('#total');
const example='第一条笔记\n\n   \t\n第二条笔记\n　\n最后一行没有换行';
function count(){total.value=field.value.split(/\r\n|\n|\r/).filter(line=>line.trim()).length;}
function reset(value){field.value=value;count();}
field.addEventListener('input',count);
document.querySelector('#clear').onclick=()=>{reset('');field.focus();};
document.querySelector('#reset').onclick=()=>reset(example);
reset(example);
</script>
</html>
'''

# 这些是已经整理好的训练材料，验收执行结果只能由本次实际运行产生。
FEATURES = {
    4: ('离线统计非空行',
        '资料整理者希望知道 UTF-8 笔记中有几行实际内容。只读源文件，不上传数据。',
        '样例输出 3，空文件与纯空白文本输出 0，读取前后源文件字节一致。',
        '命令行接收一个文件路径，兼容 UTF-8 文件头和常见换行。逐行读取，'
        '去掉行首尾空白后仍有内容才计数。无末尾换行的非空行也计入。'
        '成功时输出十进制整数；缺少文件或解码失败时返回非零，不提供估算。'
        '网页仅用于对照输入和结果，特殊 Unicode 空白以 Python 实现为准。',
        '运行 tests/test_line_count.py 的两项测试，核对中文路径、空白行、'
        '无末尾换行、源文件未改写及空文件。另用 sample.txt 运行命令行。'
        '人工步骤为打开原型，核对初始 3、清空后 0、恢复样例后 3。'
        '人工复核、超大文件与异常编码不包含在这两项自动测试中。'),
    5: ('单独显示空白行数',
        '资料整理者希望在不改变默认输出的前提下，按需查看空白行数量。',
        '保持原命令输出 3。计划增加 --details，样例应显示非空 3 行、空白 3 行。',
        '依赖 T-004 的统计口径。计划逐行区分空白行与非空行，'
        '末尾单个换行符不会凭空增加一行。本项尚未实现，不提供该参数。',
        '待实现后增加参数回归。空文件两项均为零，只有换行的单行文件应有一行空白。'
        '以现有样例核对两类计数之和为六，确认未传参数时仍只打印非空行数。'),
}


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def destination(raw):
    folder = Path(os.path.abspath(raw.expanduser()))
    ensure(folder.parent.is_dir(), '请先选择已存在的父目录')
    ensure(folder != ROOT and ROOT not in folder.parents, '目标必须位于母版之外')
    ensure(not any(p.name.lower() == '.git' or linklike(p) for p in [folder, *folder.parents]),
           '目标或上级包含链接、联接或 Git 管理目录，请使用物理路径')
    ensure(not os.path.lexists(folder), '目标已存在，即使是空目录也不会写入')
    ensure(folder.name.lower() != '.ai-kit', '请选择独立工程名称，避免被误认为侧挂目录')
    safe(folder.parent, folder.name)
    return folder


def invoke(root, *args):
    # 只调用可信母版和本次新建的工程。隔离环境变量，禁用用户包及 Git 探测外部命令。
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TMPDIR', 'TEMP', 'TMP', 'LANG', 'LC_ALL')}
    env.update(PYTHONNOUSERSITE='1', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               PATH=str(root / '.no-external-tools'))
    proc = subprocess.run([sys.executable, '-B', '-X', 'utf8', *args], cwd=root, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, timeout=90,
                          encoding='utf-8', errors='replace')
    ensure(proc.returncode == 0, '生成步骤失败 ' + str(args[0]) + '\n' +
           (proc.stdout + proc.stderr)[-1500:])
    return proc.stdout


def put(root, name, text, replace=False):
    path = safe(root, name)
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open('w' if replace else 'x', encoding='utf-8', newline='\n') as fp:
        fp.write(text)


def describe(root):
    put(root, PROTO, HTML)
    for n, (title, goal, acceptance, feature, tests) in FEATURES.items():
        invoke(root, 'aikit.py', 'feature', '--id', str(n), '--title', title, '--goal', goal,
               '--accept', acceptance, '--depends', '-' if n == 4 else 'T-004',
               '--prototype', PROTO if n == 4 else '-', '--apply')
        for kind, folder, body in [('R', '01-product', goal), ('F', '02-features', feature),
                                   ('QA', '10-testing', tests)]:
            key = f'{kind}-{n:03}'
            name = f'docs/{folder}/{key}.md'
            ensure(read(root, name).startswith('# ' + key + ' '), '草稿格式发生变化 ' + name)
            put(root, name, f'# {key} {title}\n\n关联任务 T-{n:03}。\n\n{body}\n\n'
                f'## 验收边界\n\n{acceptance}\n', replace=True)


def build(root):
    invoke(ROOT, 'aikit.py', 'init', '--profile', 'text-reader', '--require-tests',
           '--target', str(root), '--apply')
    describe(root)
    # 仅在本次新建的私有临时项目里，用练习指引替换通用的新项目欢迎页。
    put(root, 'README.md', PROJECT_README, replace=True)
    invoke(root, 'aikit.py', 'team', 'claim', 'T-004', '--owner', OWNER, '--scope',
           f'{APP},tests,sample.txt', '--contract', 'F-004,QA-004', '--next', '实现并执行两项测试',
           '--apply')
    put(root, APP, SOURCE)
    put(root, TEST, TESTS)
    put(root, 'sample.txt', SAMPLE)
    original = read(root, TRACE)
    matrix = table(original, COLUMNS)
    row = next((r for r in matrix if r[2] == 'T-004'), None)
    ensure(row is not None and row[7] == '-', 'T-004 实现列异常，请核对矩阵格式')
    row[7:] = [APP, '离线命令行，无网络接口和数据库。网页只用作原型。']
    put(root, TRACE, replace_grid(original, COLUMNS, matrix), replace=True)
    put(root, 'ai/trace.json', json.dumps({'T-004': {'tests': [TEST]}}, indent=2) + '\n')
    invoke(root, 'aikit.py', 'memory', 'add', '--task', 'T-004', '--kind', 'business',
           '--source', 'docs/02-features/F-004.md', '--text', '空白行不计入，末行无换行也要计数。', '--apply')

    ensure(invoke(root, APP, 'sample.txt').strip() == '3', '样例输出不符合验收口径')
    ensure((root / 'sample.txt').read_bytes() == SAMPLE.encode(), '样例被改写')
    result = invoke(root, 'aikit.py', 'verify', '--task', 'T-004', '--files', TEST + ',sample.txt',
                    '--run', '--', sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v')
    match = re.search(r'^记录路径：(ai/sessions/T-004-verify-[0-9a-f]{16}\.md)$', result, re.M)
    ensure(match, '未获得实际执行证据')
    receipt = match[1]
    raw = read(root, receipt)
    record = re.search(r'\x60{3}json\n(.*?)\n\x60{3}', raw, re.S)
    ensure(record, '执行证据缺少结构化记录')
    runs = json.loads(record[1])['runs']
    ensure(len(runs) == 1 and runs[0]['counts'] == [2, 0, 0] and runs[0]['exit'] == 0
           and '验收结论：通过' in raw, '两项测试未全部通过，终止生成')
    invoke(root, 'aikit.py', 'task', 'T-004', '--state', '待验收', '--evidence', receipt,
           '--next', NEXT, '--apply')
    global_before = read(root, 'ai/HANDOFF.md')
    invoke(root, 'aikit.py', 'handoff', '--isolated', '--task', 'T-004', '--owner', OWNER,
           '--summary', '已实现非空行统计并运行样例和两项自动测试。保留人工复核。', '--files',
           f'{APP},{TEST},sample.txt', '--check', '人工核对离线网页原型与命令行计数',
           '--result', '人工复核未执行。自动测试两项通过，样例输出 3。机器证据见 ' + receipt,
           '--verdict', '未执行', '--base', '独立教学工程，生成器没有建立 Git 仓库',
           '--sync', '只在本机生成，未提交或上传', '--risk', '超大文件和异常编码尚未专项验收',
           '--next', NEXT, '--apply')
    ensure(global_before == read(root, 'ai/HANDOFF.md'), '隔离交接意外改变了全局交接页')
    invoke(root, 'aikit.py', 'check')
    invoke(root, 'aikit.py', 'team', 'check')
    invoke(root, 'aikit.py', 'trace', 'R-004')
    return receipt


def install(stage, target):
    # 先完整自测，再独占目标目录。即使另一个进程先建了空目录，也禁止合并。
    destination(target)
    target.mkdir()
    for file in sorted(stage.rglob('*')):
        ensure(not linklike(file), '临时工程含链接，停止复制')
        dest = safe(target, file.relative_to(stage).as_posix())
        ensure(not linklike(target), '目标目录变为链接')
        if file.is_dir():
            dest.mkdir()
        else:
            ensure(file.is_file(), '临时工程包含特殊文件')
            with file.open('rb') as source, dest.open('xb') as output:
                shutil.copyfileobj(source, output)


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--target', type=Path, required=True, help='一个尚不存在且位于母版外的项目目录')
    p.add_argument('--apply', action='store_true', help='在私有临时目录生成、测试，再独占新建目标')
    a = p.parse_args()
    target = destination(a.target)
    print('教学项目目标', target)
    print('将从 text-reader 新建独立项目，登记 T-004 与 T-005，生成代码、样例、原型和两项测试。')
    print('将认领 T-004、记录业务记忆、执行样例和 unittest，保存机器证据和任务隔离交接。')
    if not a.apply:
        invoke(ROOT, 'aikit.py', 'init', '--profile', 'text-reader', '--require-tests',
               '--target', str(target))
        print('仅预演，没有新建目录或执行演示测试。确认后追加 --apply。')
        return
    with tempfile.TemporaryDirectory(prefix='.aikit-demo-', dir=target.parent) as folder:
        stage = Path(folder).resolve() / 'app'
        receipt = build(stage)
        install(stage, target)
    print('已生成。样例输出 3，两项 unittest 通过，人工复核未执行，T-004 待验收。')
    print('实际机器证据', receipt)
    print('请进入新目录，运行 python line_count.py sample.txt 或 python aikit.py dashboard。')


if __name__ == '__main__':
    try:
        entry(main)
    except subprocess.TimeoutExpired:
        sys.exit('演示命令超时，已停止生成。')
