"""在真实的临时项目里走统一入口，验证恢复、隔离和旧记录兼容。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CommandTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='kit-cli-')
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()
        self.app = self.tmp / '新项目 甲'

    def cmd(self, *args, root=None, code=0, stdin=''):
        p = subprocess.run([sys.executable, '-B', str((root or self.app) / 'aikit.py'), *args],
                           cwd=self.tmp, text=True, encoding='utf-8', input=stdin, timeout=45,
                           env=dict(os.environ, PYTHONUTF8='1'), capture_output=True)
        out = p.stdout + p.stderr
        self.assertNotIn('Traceback', out, out)
        self.assertEqual(p.returncode, code, out[-1000:])
        return out

    def init(self, *args):
        self.cmd('init', '--target', str(self.app), '--profile', 'text-reader', *args, '--apply', root=ROOT)

    def feature(self, n):
        return self.cmd('feature', '--id', str(n), '--title', f'独立功能{n}', '--goal', '离线测试',
                        '--accept', f'检查结果{n}', '--depends', '-', '--api', '--db', '--apply')

    def note(self, key, action, verdict='未执行', result='只保存现场，尚未测试'):
        return ['--task', key, '--base', '本地演练', '--files', 'AGENTS.md', '--summary', action,
                '--next', '接着' + action, '--check', '本地文件核对', '--result', result, '--verdict', verdict]

    def test_help_profile_and_wizard(self):
        self.assertIn('v2.1.0', self.cmd('--version', root=ROOT))
        self.assertIn('退出', self.cmd(stdin='0\n', root=ROOT))
        self.cmd('typo', root=ROOT, code=2)
        self.cmd('init', '--profile', 'text-reader', '--config', 'abc', '--target', str(self.app),
                 root=ROOT, code=2)
        self.cmd('init', '--profile', 'text-reader', '--target', str(self.app), root=ROOT)
        setup = '1\n1\n5\n\n\n\n' + str(self.app) + '\n'
        self.cmd(stdin=setup + '\n', root=ROOT)
        self.assertFalse(self.app.exists())
        self.cmd(stdin=setup + 'yes\n', root=ROOT)
        self.assertIn('T-001', self.cmd(stdin='2\n'))
        self.assertEqual((self.app / 'project.yaml').read_text(encoding='utf-8'),
                         (ROOT / 'examples/text-reader.yaml').read_text(encoding='utf-8'))
        self.assertTrue((self.app / '.ai-template/baseline.json').is_file())
        self.cmd('init', code=2)
        self.assertIn('无需变更', self.cmd('upgrade', '--target', str(self.app), root=ROOT))

    def test_start_status_and_flags(self):
        self.init('--require-tests')
        self.assertEqual(json.loads((self.app / 'ai/quality.json').read_text()), {'business': ['test']})
        self.assertEqual(json.loads(self.cmd('status', '--json'))['总览']['有效任务'], 3)
        self.cmd('start', '--level', 'L1')
        self.cmd('start', '--strict', code=1)
        self.cmd('finish', '--apply', code=2)
        self.cmd('finish', '--task', 'T-001', '--apply', code=2)
        self.feature(4)
        self.assertIn('必需执行关卡：test', self.cmd('context', '--task', 'T-004'))
        self.assertNotIn('必需执行关卡', self.cmd('context', '--task', 'T-001'))
        self.assertNotIn('QA-002', self.cmd('context', '--task', 'T-001'))

    def test_task_isolation_recovery_and_history(self):
        self.init()
        self.feature(4)
        self.feature(5)
        for n in (4, 5):
            key = f'T-00{n}'
            self.cmd('task', key, '--state', '进行中', '--owner', '开发甲', '--next', f'核查依赖{n}', '--apply')
            self.cmd('handoff', *self.note(key, f'排查故障{n}'), '--apply')
        self.assertIn('目标任务：T-005', self.cmd('start'))
        self.cmd('handoff', *self.note('T-004', '修复第一项'), '--apply')
        self.cmd('task', 'T-004', '--state', '进行中', '--next', '优先补回归', '--focus', 'T-005', '--apply')
        self.assertIn('排查故障5', self.cmd('context'))
        self.assertNotIn('优先补回归', self.cmd('context'))
        (self.app / 'ai/DECISIONS.md').write_text('T-004决定甲\nAPI-004决策乙\nT-0041错误项\n', encoding='utf-8')
        core = self.cmd('context', '--task', 'T-004', '--level', 'core')
        self.assertIn('优先补回归', core)
        self.assertNotIn('API-004', core)
        normal = self.cmd('context', '--task', 'T-004')
        self.assertIn('API-004', normal)
        self.assertIn('DB-004', normal)
        self.assertNotIn('排查故障4', normal)
        full = self.cmd('history', '--task', 'T-004', '--limit', '9000')
        for text in ('排查故障4', '决定甲', '决策乙', '修复第一项'):
            self.assertIn(text, full)
        for text in ('错误项', '排查故障5', '独立功能5', '检查结果5'):
            self.assertNotIn(text, full)
        self.assertLessEqual(len(self.cmd('context', '--task', 'T-004', '--limit', '1000')), 1000)

    def test_old_sessions_recovered_without_index(self):
        self.init()
        self.cmd('handoff', *self.note('T-001', '回看第一份记录'), '--apply')
        self.cmd('handoff', *self.note('T-003', '环境检查内容'), '--apply')
        shutil.rmtree(self.app / 'ai/tasks')
        result = self.cmd('context', '--task', 'T-001')
        self.assertIn('回看第一份记录', result)
        self.assertNotIn('环境检查内容', result)
        self.assertFalse((self.app / 'ai/tasks').exists())

    def test_finish_preserves_status_and_sync_snapshot(self):
        self.init()
        snapshot = str(self.tmp / '换机.json')
        args = self.note('T-001', '核实目录')
        self.cmd('finish', *args)
        self.assertFalse((self.app / 'ai/tasks').exists())
        self.cmd('finish', *args, '--apply', '--export', snapshot, code=2)
        self.cmd('finish', *args, '--apply', '--expect', 'invalid', code=2)
        self.assertFalse((self.app / 'ai/tasks').exists())
        self.cmd('finish', *args, '--apply')
        self.assertIn('核实目录', self.cmd('start'))
        self.assertEqual(json.loads(self.cmd('status', '--json'))['总览']['状态']['未开始'], 3)
        self.cmd('finish', '--export', snapshot)
        self.cmd('start', '--compare', snapshot)
        self.cmd('finish', '--export', snapshot, code=2)

    def test_conflicting_index_and_bad_pass(self):
        self.init()
        for result in ('【待填写】', '退出码 1', '未执行', '构建失败', '1 failed', '失败', '共3项，1项失败', 'exit code 1', 'FAIL: assertion', 'tests: 10, failures: 1, errors: 0'):
            self.cmd('handoff', *self.note('T-001', '核对入口', '通过', result), '--apply', code=2)
        path = self.app / 'ai/tasks/T-001/RESUME.md'
        path.parent.mkdir(parents=True)
        path.write_text('个人笔记', encoding='utf-8')
        self.cmd('handoff', *self.note('T-001', '进入现场'), '--apply', code=2)
        self.assertEqual(path.read_text(encoding='utf-8'), '个人笔记')
        self.assertNotIn('进入现场', (self.app / 'ai/HANDOFF.md').read_text(encoding='utf-8'))

    def test_task_filter_and_stored_test(self):
        self.init()
        self.cmd('task', 'T-001', '--state', '阻塞', '--note', '暂不具备条件', '--next', '等待核实', '--apply')
        self.assertIn('目标任务：无', self.cmd('context'))
        self.feature(4)
        self.assertIn('目标任务：T-004', self.cmd('context'))
        output = self.cmd('verify', '--task', 'T-001', '--gate', 'check', '--run', '--',
                          sys.executable, '-B', 'aikit.py', 'check')
        path = re.search('记录路径：(.+)', output)[1]
        self.assertIn(path, self.cmd('context', '--task', 'T-001'))
        self.assertNotIn(path, self.cmd('context'))

    def test_sidecar_and_target_guard(self):
        self.app.mkdir()
        self.init('--mode', 'sidecar')
        self.assertIn('目标任务：T-001', self.cmd('start', '--root', str(self.app), root=ROOT))
        for name in ['check', 'status', 'context', 'history']:
            self.cmd(name, '--root', str(self.app), root=ROOT)
        self.cmd('finish', root=self.app / '.ai-kit')
        self.assertFalse((self.app / 'aikit.py').exists())
        self.app = self.tmp / '保留旧基线'
        path = self.app / '.ai-template/baseline.json'
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{}')
        self.cmd('init', '--mode', 'adopt', '--profile', 'text-reader', '--target', str(self.app),
                 '--apply', code=2, root=ROOT)
        self.assertEqual(path.read_bytes(), b'{}')
        self.assertFalse((self.app / 'README.md').exists())


if __name__ == '__main__':
    unittest.main()
