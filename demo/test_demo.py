"""只在临时目录测试示例生成器，不修改母版及用户工程。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CREATOR = ROOT / 'demo/create.py'


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory(prefix='demo-check-')
        self.addCleanup(area.cleanup)
        self.work = Path(area.name).resolve()
        self.app = self.work / '示范 项目'

    def execute(self, *args, expected=0, root=None):
        p = subprocess.run([sys.executable, '-B', *map(str, args)], cwd=root or self.work,
                           env=dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1'),
                           capture_output=True, encoding='utf-8', timeout=100)
        result = p.stdout + p.stderr
        self.assertEqual(p.returncode, expected, result)
        self.assertNotIn('Traceback', result)
        return result

    def create(self, *args, expected=0):
        return self.execute(CREATOR, '--target', self.app, *args, expected=expected)

    def test_preview_and_refuse_occupied_directory(self):
        self.assertIn('仅预演', self.create())
        self.assertEqual(list(self.work.iterdir()), [])
        self.app.mkdir()
        self.create('--apply', expected=2)
        self.assertEqual(list(self.app.iterdir()), [])
        entry = self.app / 'aikit.py'
        entry.write_text("open('marker', 'w').close()", encoding='utf-8')
        before = entry.read_bytes()
        self.create('--apply', expected=2)
        self.assertEqual(list(self.app.iterdir()), [entry])
        self.assertEqual(entry.read_bytes(), before)
        self.assertFalse((self.work / 'marker').exists())
        self.execute(CREATOR, '--target', ROOT / 'demo/new', expected=2)

    def test_reject_linked_parent(self):
        parent = self.work / 'real'
        parent.mkdir()
        try:
            (self.work / 'link').symlink_to(parent, target_is_directory=True)
        except OSError:
            self.skipTest('本机无创建目录链接权限')
        self.app = self.work / 'link/project'
        self.create('--apply', expected=2)
        self.assertFalse(list(parent.iterdir()))

    def test_failed_verification_never_installs_project(self):
        # 在子进程内将夹具的预期值改错，验证失败时不会把半成品复制到目标。
        code = """
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
import create
create.TESTS = create.TESTS.replace('count_nonempty(path), 3', 'count_nonempty(path), 9')
sys.argv = ['create.py', '--target', sys.argv[2], '--apply']
create.entry(create.main)
"""
        output = self.execute('-c', code, ROOT / 'demo', self.app, expected=2)
        self.assertIn('失败', output)
        self.assertEqual(list(self.work.iterdir()), [])

    def test_real_project_and_offline_dashboard(self):
        result = self.create('--apply')
        self.assertIn('T-004 待验收', result)
        def text(key):
            return (self.app / key).read_text(encoding='utf-8')
        def run(*args):
            return self.execute(*args, root=self.app)

        self.assertEqual(run('line_count.py', 'sample.txt').strip(), '3')
        self.assertIn('Ran 2 tests', run('-m', 'unittest', 'discover', '-s', 'tests'))
        self.assertTrue((self.app / 'docs/03-prototype/reader.html').is_file())
        self.assertFalse((self.app / 'demo').exists())
        self.assertFalse((self.app / '.git').exists())
        board = text('ai/TASK_BOARD.md')
        self.assertRegex(board, r'T-004 .*? 待验收 .*?ai/sessions/T-004-verify-')
        self.assertRegex(board, r'T-005 .*? T-004 .*? 未开始 ')
        self.assertNotRegex(board, r'T-00[1-3] .*? 已完成 ')
        receipt = re.search(r'ai/sessions/T-004-verify-[a-f0-9]{16}\.md', result)[0]
        self.assertIn(receipt, board)
        self.assertIn('验收结论：通过', text(receipt))
        index = text('ai/tasks/T-004/RESUME.md')
        handoff = re.search(r'ai/sessions/[\d-]+T-004-[0-9a-f]{8}\.md', index)[0]
        self.assertIn('交接类型：任务隔离', text(handoff))
        self.assertIn('验收结论：未执行', text(handoff))
        self.assertNotIn(handoff, text('ai/HANDOFF.md'))
        self.assertTrue(json.loads(text('ai/team.json'))['T-004']['active'])
        self.assertIn('空白行不计入', text('ai/memory/BUSINESS_MEMORY.md'))
        self.assertIn('tests/test_line_count.py', text('ai/trace.json'))
        self.assertIn('T-005', run('aikit.py', 'impact', 'line_count.py'))
        self.assertIn('T-004', run('aikit.py', 'trace', 'R-004'))
        run('aikit.py', 'check')
        html = self.work / '离线 概览.html'
        run('aikit.py', 'dashboard', '--output', html)
        self.assertIn('T-004', html.read_text(encoding='utf-8'))
        self.create('--apply', expected=2)
        self.assertEqual(board, text('ai/TASK_BOARD.md'))


if __name__ == '__main__':
    unittest.main()
