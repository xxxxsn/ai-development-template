"""本机服务及离线报告测试。使用临时工程，不连接外部地址。"""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.app = self.folder / '工作区'
        self.env = dict(os.environ, PYTHONUTF8='1', HOME=str(self.folder), USERPROFILE=str(self.folder))
        self.cmd('init', '--target', str(self.app), '--profile', 'text-reader', '--apply', root=ROOT)
        self.out = self.folder / '本机报告.html'

    def cmd(self, *args, root=None, ok=True):
        p = subprocess.run([sys.executable, '-B', 'aikit.py', *args], cwd=root or self.app,
                           text=True, encoding='utf-8', capture_output=True, timeout=45, env=self.env)
        self.assertEqual(p.returncode == 0, ok, p.stderr[-600:] + p.stdout[-300:])
        self.assertNotIn('Traceback', p.stderr)
        return p.stdout

    def page(self):
        self.cmd('dashboard', '--output', str(self.out))
        body = self.out.read_text(encoding='utf-8')
        data = json.loads(re.search(r'id="model">(.+?)</script>', body)[1])
        return data, body

    def test_snapshot_not_source_or_private_settings(self):
        (self.app / '.env').write_text('APP_ENV=neverShowThisValue', encoding='utf-8')
        (self.app / 'secret.py').write_text('raise Exception("neverExecuteMe")', encoding='utf-8')
        self.cmd('preferences', 'set', 'documentation=简明', '--apply')
        self.cmd('feature', '--id', '4', '--title', '</script><script>alert(42)</script>',
                 '--goal', '本地演练', '--accept', '空文件', '--depends', '-', '--apply')
        self.cmd('memory', 'add', '--task', 'T-004', '--kind', 'business', '--text', '演练记忆',
                 '--source', 'docs/02-features/F-004.md', '--apply')
        self.cmd('team', 'claim', 'T-004', '--scope', 'src', '--owner', '助手甲', '--next', '补测试', '--apply')
        data, html = self.page()
        self.assertFalse(data['live'])
        self.assertEqual('T-004', data['next'])
        self.assertEqual('助手甲', data['claims']['T-004']['owner'])
        self.assertIn('演练记忆', data['memory'][0]['内容'])
        for word in ('neverShowThisValue', 'neverExecuteMe', '简明', '<script>alert(42)', '/*AIKIT_PAYLOAD*/'):
            self.assertNotIn(word, html)
        self.assertIn('Content-Security-Policy', html)

    def test_refuse_existing_inside_or_wrong_destination(self):
        self.page()
        original = self.out.read_bytes()
        for name in (self.out, self.app / 'inside.html', self.folder / 'bad.txt'):
            self.cmd('dashboard', '--output', str(name), ok=False)
        self.assertEqual(self.out.read_bytes(), original)
        self.assertFalse((self.app / 'inside.html').exists())
        self.cmd('dashboard', '--port', '65600', '--no-open', ok=False)

    def test_invalid_board_marked_unverified(self):
        b = self.app / 'ai/TASK_BOARD.md'
        b.write_text(b.read_text(encoding='utf-8').replace('任务 | 阶段', '错列 | 阶段'), encoding='utf-8')
        data, _ = self.page()
        self.assertTrue(data['errors'])

    def test_local_service_and_refresh(self):
        process = subprocess.Popen([sys.executable, '-B', 'scripts/dashboard.py', '--no-open'],
                                   stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, cwd=self.app,
                                   env=self.env, text=True, encoding='utf-8')
        try:
            process.stdout.readline()
            u = urlsplit(process.stdout.readline().strip())
            self.assertEqual('127.0.0.1', u.hostname)
            self.assertGreater(len(u.path), 24)

            def request(path, headers=None, method='GET'):
                with closing(HTTPConnection(u.hostname, u.port, timeout=30)) as client:
                    client.request(method, path, headers=headers or {})
                    resp = client.getresponse()
                    return resp.status, resp.read().decode(), resp.getheader('Cache-Control')

            self.assertEqual(404, request('/')[0])
            self.assertEqual(404, request(u.path + 'project.yaml')[0])
            self.assertEqual(404, request(u.path, {'Host': 'invalid.local'})[0])
            self.assertEqual(404, request(u.path, {'Sec-Fetch-Site': 'cross-site'})[0])
            self.assertNotEqual(200, request(u.path, method='POST')[0])
            status, body, cache = request(u.path)
            self.assertEqual((status, cache), (200, 'no-store'))
            self.assertNotIn('后来加入的任务', body)
            live = json.loads(re.search(r'id="model">(.+?)</script>', body)[1])
            snapshot, _ = self.page()
            self.assertTrue(live['live'])
            for field in ('productPrompts', 'productStages', 'productExamples'):
                self.assertEqual(live[field], snapshot[field])
            self.assertEqual(len(live['productPrompts']), 6)
            self.cmd('feature', '--id', '4', '--title', '后来加入的任务', '--goal', '查看', '--accept', '展示', '--apply')
            self.assertIn('后来加入的任务', request(u.path)[1])
        finally:
            process.terminate()
            process.wait(timeout=15)
            process.stdout.close()


if __name__ == '__main__':
    unittest.main()
