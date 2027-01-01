"""升级与回退回归。仅在临时母版、测试工作区及临时主目录中执行，不访问网络。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'scripts/distribution.json'
META = '.ai-template/baseline.json'
KIT = 'scripts/kit.py'


def snapshot(root):
    return {f.relative_to(root).as_posix(): f.read_bytes()
            for f in root.rglob('*') if f.is_file()}


def refresh(root):
    entries = {f.relative_to(root).as_posix(): hashlib.sha256(
        f.read_text(encoding='utf-8-sig').encode()).hexdigest()
        for f in root.rglob('*') if f.is_file() and f != root / MANIFEST}
    (root / MANIFEST).write_text(json.dumps(entries), encoding='utf-8')


@unittest.skipUnless((ROOT / MANIFEST).is_file(), '请从发行母版运行')
class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='upgrade-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / 'home'
        self.home.mkdir()
        self.new = self.base / '新版'
        self.app = self.base / '旧 项目'
        for name in json.loads((ROOT / MANIFEST).read_text(encoding='utf-8')):
            dest = self.new / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
        for f in (ROOT / 'scripts').iterdir():
            if f.is_file() and f.name != 'distribution.json':
                shutil.copyfile(f, self.new / 'scripts' / f.name)
        shutil.copyfile(ROOT / 'aikit.py', self.new / 'aikit.py')
        refresh(self.new)

    def cmd(self, *args, origin=None, script='upgrade', code=0):
        folder = origin or self.new
        cli = [str(folder / 'aikit.py'), 'upgrade'] if script == 'upgrade' else [
            str(folder / 'scripts' / (script + '.py'))]
        p = subprocess.run([sys.executable, '-B', *cli, '--target', str(self.app), *args], cwd=self.base, timeout=40,
                           env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                                    PYTHONUTF8='1'), text=True, encoding='utf-8', capture_output=True)
        result = p.stdout + p.stderr
        self.assertNotIn('Traceback', result, result)
        self.assertEqual(p.returncode, code, result)
        return result

    def init(self, mode='new', origin=None):
        self.cmd('--name', '测试项目', '--code', 'test-app', '--mode', mode, '--apply',
                 origin=origin, script='init-project')

    def prepare(self, mode='new'):
        self.init(mode=mode)
        root = self.app / '.ai-kit' if mode == 'sidecar' else self.app
        if not (root / META).is_file():
            # 允许在本地开发期的独立测试母版中验证基线接口。
            self.fail('初始化未按契约保存 .ai-template/baseline.json')
        with (self.new / KIT).open('a', encoding='utf-8') as fp:
            fp.write('\n# 测试升级内容\n')
        (self.new / 'scripts/new.py').write_text('# 新增工具\n', encoding='utf-8')
        refresh(self.new)
        return root

    def apply(self):
        result = self.cmd('--apply')
        self.assertIn('备份 ID：', result)
        return re.search('备份 ID：([a-zA-Z0-9-]+)', result)[1]

    def test_preview_update_and_rollback(self):
        root = self.prepare()
        (root / KIT).write_bytes((root / KIT).read_text(encoding='utf-8').replace('\n', '\r\n').encode())
        for key in ['README.md', 'CHANGELOG.md', 'ai/PROJECT_CONTEXT.md',
                    'docs/02-features/README.md', '.gitignore', 'rules/GENERAL.md']:
            (root / key).write_text('只保留在本项目的资料', encoding='utf-8')
        before = snapshot(root)
        self.assertIn('仅预演', self.cmd())
        self.assertIn('仅预演', self.cmd('--check'))
        self.assertEqual(before, snapshot(root))
        self.assertFalse(list(self.home.iterdir()))
        ident = self.apply()
        after = snapshot(root)
        self.assertEqual({KIT, 'scripts/new.py', META},
                         {k for k in after if before.get(k) != after[k]})
        self.assertIn('无需变更', self.cmd('--apply'))
        self.cmd('--rollback', ident)
        self.assertEqual(snapshot(root), after)
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(before, snapshot(root))
        self.assertIn('无需变更', self.cmd('--rollback', ident))

    def test_adopt_entry_and_sidecar(self):
        self.app.mkdir()
        (self.app / 'AGENTS.md').write_text('保留我的项目指令', encoding='utf-8')
        root = self.prepare('adopt')
        before = snapshot(root)
        self.assertIn('保留自有助手入口', self.cmd())
        ident = self.apply()
        self.assertEqual((root / 'AGENTS.md').read_bytes(), before['AGENTS.md'])
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(before, snapshot(root))
        self.app = self.base / '独立项目'
        self.app.mkdir()
        (self.app / 'README.md').write_text('不改主目录', encoding='utf-8')
        root = self.prepare('sidecar')
        before = snapshot(self.app)
        ident = self.apply()
        self.assertTrue((root / 'scripts/new.py').exists())
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(snapshot(self.app), before)

    def test_conflicts_do_not_modify(self):
        root = self.prepare()
        original = (root / KIT).read_bytes()
        (root / KIT).write_bytes(b'# custom')
        before = snapshot(root)
        self.assertIn('冲突', self.cmd('--apply', code=1))
        self.assertEqual(snapshot(root), before)
        (root / KIT).write_bytes(original)
        (root / 'scripts/new.py').write_bytes(b'# collision')
        self.cmd('--apply', code=1)
        self.assertFalse(list(self.home.iterdir()))

    def test_backup_rejects_other_project_and_tamper(self):
        self.prepare()
        ident = self.apply()
        original = self.app
        self.app = self.base / '副本'
        shutil.copytree(original, self.app)
        self.cmd('--rollback', ident, '--apply', code=2)
        self.app = original
        self.cmd('--rollback', '../secret', '--apply', code=2)
        before = snapshot(self.app)
        backup = next(self.home.rglob('backup.json'))
        backup.write_bytes(backup.read_bytes() + b' ')
        self.cmd('--rollback', ident, '--apply', code=2)
        self.assertEqual(before, snapshot(self.app))

    def test_local_change_after_upgrade_blocks_rollback(self):
        root = self.prepare()
        ident = self.apply()
        (root / 'scripts/new.py').write_bytes(b'# user changed this')
        before = snapshot(root)
        self.cmd('--rollback', ident, '--apply', code=1)
        self.assertEqual(before, snapshot(root))

    def test_lock_invalid_manifest_and_home_in_git(self):
        root = self.prepare()
        before = snapshot(root)
        lock = root / '.ai-kit.lock'
        lock.write_bytes(b'100')
        self.cmd('--apply', code=2)
        self.assertEqual(lock.read_bytes(), b'100')
        lock.unlink()
        (self.home / '.git').mkdir()
        self.cmd('--apply', code=2)
        (self.home / '.git').rmdir()
        (self.new / 'scripts/new.py').write_bytes(b'# corrupt')
        self.cmd('--apply', code=2)
        self.assertEqual(before, snapshot(root))

    def test_links_rejected(self):
        root = self.prepare()
        path = root / 'scripts/new.py'
        outside = self.home / 'outside'
        outside.write_bytes(b'protected')
        try:
            path.symlink_to(outside)
        except OSError as e:
            self.skipTest('本机无法创建链接：' + str(e))
        self.cmd('--apply', code=2)
        self.assertEqual(outside.read_bytes(), b'protected')
        path.unlink()
        (self.home / '.ai-kit').symlink_to(root, target_is_directory=True)
        self.cmd('--apply', code=2)
        self.assertFalse(path.exists())

    def test_restore_after_interruption(self):
        root = self.prepare()
        before = snapshot(root)
        # 仅在子进程中注入第二次写入失败。常规故障应自动恢复，强制退出则用已有备份回退。
        probe = """
import os, sys
sys.path.insert(0, sys.argv[1])
import upgrade
n = 0
replace = upgrade.replace_one
def inject(*args):
    global n
    n += 1
    if n == 2:
        if hard:
            os._exit(44)
        raise OSError('模拟写入失败')
    replace(*args)
upgrade.replace_one = inject
hard = sys.argv[2] == 'hard'
sys.argv = ['upgrade.py', '--target', sys.argv[3], '--apply']
upgrade.entry(upgrade.main)
"""
        for failure, code in [('soft', 2), ('hard', 44)]:
            p = subprocess.run([sys.executable, '-B', '-c', probe, str(self.new / 'scripts'),
                                failure, str(root)], cwd=self.base, timeout=30,
                               env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                                        PYTHONUTF8='1'), text=True, encoding='utf-8', capture_output=True)
            self.assertEqual(p.returncode, code, p.stdout + p.stderr)
            ident = re.search('备份 ID：([a-zA-Z0-9-]+)', p.stdout)[1]
            if failure == 'hard':
                # 确认注入故障的子进程已结束后，仅在临时测试工作区清理残留锁。
                (root / '.ai-kit.lock').unlink()
                self.assertNotEqual(before, snapshot(root))
                self.cmd('--rollback', ident, '--apply')
            self.assertEqual(before, snapshot(root))

    def test_legacy_releases_from_local_tags(self):
        # 无网络：只有可信本地母版检出且已含两个标签时才执行旧版本真实生成测试。
        if not shutil.which('git') or not (ROOT / '.git').exists():
            self.skipTest('无本地 Git 标签，跳过真实发行版集成测试')
        for tag in ['v2.0.0', 'v2.0.1']:
            if subprocess.run(['git', '-C', str(ROOT), 'show-ref', '--verify', '--quiet',
                               'refs/tags/' + tag]).returncode:
                self.skipTest('当前检出缺少历史标签 ' + tag)
            old = self.base / tag
            raw = subprocess.check_output(['git', '-C', str(ROOT), 'archive', '--format=zip', tag])
            import io
            import zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                archive.extractall(old)
            for mode in ('new', 'adopt', 'sidecar'):
                self.app = self.base / (tag + mode)
                if mode != 'new':
                    self.app.mkdir()
                    (self.app / 'AGENTS.md').write_text('项目已有入口', encoding='utf-8')
                self.init(mode, old)
                before = snapshot(self.app)
                self.assertIn('2.0.0 / 2.0.1', self.cmd('--check'))
                self.assertEqual(snapshot(self.app), before)
                ident = self.apply()
                root = self.app / '.ai-kit' if mode == 'sidecar' else self.app
                self.assertTrue((root / META).is_file())
                self.assertTrue((root / 'aikit.py').is_file())
                self.cmd('--rollback', ident, '--apply')
                self.assertEqual(before, snapshot(self.app))


if __name__ == '__main__':
    unittest.main()
