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
LEGACY = 'scripts/upgrade-legacy.json'
KIT = 'scripts/kit.py'
PANELS = ('scripts/dashboard.html', 'scripts/prompt_center.html', 'scripts/product_panel.html')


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
        for f in (ROOT / 'scripts').rglob('*'):
            if f != ROOT / MANIFEST and f.is_file() and (
                    f.suffix in ('.py', '.md', '.json') or f.relative_to(ROOT).as_posix() in PANELS):
                dest = self.new / f.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, dest)
        shutil.copyfile(ROOT / 'aikit.py', self.new / 'aikit.py')
        refresh(self.new)

    def invoke(self, cli, code=0):
        p = subprocess.run([sys.executable, '-B', *cli], cwd=self.base, timeout=40,
                           env=dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                                    PYTHONUTF8='1'), text=True, encoding='utf-8', capture_output=True)
        result = p.stdout + p.stderr
        self.assertNotIn('Traceback', result, result)
        self.assertEqual(p.returncode, code, result)
        return result

    def cmd(self, *args, origin=None, script='upgrade', code=0):
        folder = origin or self.new
        cli = [str(folder / 'aikit.py'), 'upgrade'] if script == 'upgrade' else [
            str(folder / 'scripts' / (script + '.py'))]
        return self.invoke([*cli, '--target', str(self.app), *args], code)

    def init(self, mode='new', origin=None, *args):
        self.cmd('--name', '测试项目', '--code', 'test-app', '--mode', mode, '--apply', *args,
                 origin=origin, script='init-project')

    def prepare(self, mode='new'):
        self.init(mode=mode)
        root = self.app / '.ai-kit' if mode == 'sidecar' else self.app
        # 无 Git 的解压版也能测试升级。用隔离副本构造一对匹配的发行基线，
        # 不复用工作区声明作为正式发行依据。另有独立测试直接使用真实历史标签。
        meta = json.loads((root / META).read_text(encoding='utf-8'))
        self.assertEqual(meta['release'], '2.3.0')
        meta['release'] = '2.2.0'
        (root / META).write_text(json.dumps(meta), encoding='utf-8')
        versions = json.loads((self.new / LEGACY).read_text(encoding='utf-8'))
        versions['2.2.0'] = {k: v for k, v in meta['managed'].items()
                             if versions['2.0.0'].get(k) != v}
        (self.new / LEGACY).write_text(json.dumps(versions), encoding='utf-8')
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
        self.assertEqual({KIT, 'scripts/new.py', META, LEGACY},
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

    def test_absent_damaged_or_future_metadata(self):
        self.init()
        path = self.app / META
        expected = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(expected['schema'], '2.0.0')
        self.assertEqual(expected['release'], '2.3.0')
        self.assertIn('无需变更', self.cmd('--apply'))
        # 确保即使伪造的摘要与定制文件一致，也不能把它当作发行版覆盖。
        (self.app / KIT).write_bytes(b'# local changes')
        altered = {**expected['managed'], KIT: hashlib.sha256(b'# local changes').hexdigest()}
        for case in [None, '损坏', '{}', {'release': '2.4.0'}, {'release': '2.0.1'},
                     {'release': '2.2.1'}, {'release': '2.2.0'}, {'release': '2.1.0'}, {'release': []},
                     {'schema': '9'}, {'format': True}, {'managed': altered},
                     {'managed': {KIT: expected['managed'][KIT]}}, {'unknown': True}]:
            with self.subTest(case=str(case)[:40]):
                if case is None:
                    path.unlink()
                else:
                    raw = json.dumps({**expected, **case}) if isinstance(case, dict) else case
                    path.write_text(raw, encoding='utf-8')
                before = snapshot(self.app)
                self.cmd('--check', code=2)
                self.cmd('--apply', code=2)
                self.assertEqual(before, snapshot(self.app))
        self.assertFalse(list(self.home.iterdir()))

    def test_missing_templates_and_unapproved_html(self):
        listing = self.new / MANIFEST
        original = json.loads(listing.read_text(encoding='utf-8'))
        self.init()
        before = snapshot(self.app)
        reduced = {k: v for k, v in original.items() if k != 'scripts/product_prompts.py'}
        listing.write_text(json.dumps(reduced), encoding='utf-8')
        self.assertIn('清单缺少 scripts/product_prompts.py', self.cmd('--apply', code=2))
        self.assertIn('缺少产品经理阶段提示词', self.cmd('--mode', 'adopt', script='init-project', code=2))
        self.assertEqual(snapshot(self.app), before)
        for missing in PANELS:
            reduced = {k: v for k, v in original.items() if k != missing}
            listing.write_text(json.dumps(reduced), encoding='utf-8')
            self.assertIn('清单缺少', self.cmd('--apply', code=2))
            self.assertEqual(snapshot(self.app), before)
            self.assertIn('面板模板不完整', self.cmd('--mode', 'adopt', script='init-project', code=2))
        listing.write_text(json.dumps({**original, 'scripts/private.HTML': '1' * 64}), encoding='utf-8')
        self.assertIn('未批准的 HTML', self.cmd('--mode', 'adopt', script='init-project', code=2))
        duplicate = '{"scripts/dashboard.html": "1",' + json.dumps(original)[1:]
        for malformed in ('[]', duplicate, json.dumps({**original, KIT.upper(): original[KIT]})):
            listing.write_text(malformed, encoding='utf-8')
            self.cmd('--mode', 'adopt', script='init-project', code=2)
            self.cmd('--apply', code=2)
        self.assertEqual(snapshot(self.app), before)

    def test_scope_of_update(self):
        root = self.prepare()
        additions = ('scripts/辅助/说明.md', 'scripts/辅助/tool.py', 'scripts/辅助/config.json')
        ignored = ('scripts/not-dashboard.html', 'docs/新增草稿.md', 'ai/memory/现场.md')
        for key in [*additions, *ignored]:
            path = self.new / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('新增测试内容', encoding='utf-8')
        refresh(self.new)
        before = snapshot(root)
        ident = self.apply()
        for key in additions:
            self.assertEqual((root / key).read_bytes(), (self.new / key).read_bytes())
        for key in ignored:
            self.assertFalse((root / key).exists())
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(before, snapshot(root))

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

    def from_tag(self, tag):
        # 只使用可信本地历史标签，绝不联网获取缺失的标签。
        if not shutil.which('git') or not (ROOT / '.git').exists():
            self.skipTest('无本地 Git 标签，跳过真实发行版集成测试')
        if subprocess.run(['git', '-C', str(ROOT), 'show-ref', '--verify', '--quiet',
                           'refs/tags/' + tag]).returncode:
            self.skipTest('当前检出缺少历史标签 ' + tag)
        old = self.base / tag
        raw = subprocess.check_output(['git', '-C', str(ROOT), 'archive', '--format=zip',
                                       'refs/tags/' + tag])
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(old)
        return old

    def test_legacy_releases_from_local_tags(self):
        for tag in ['v2.0.0', 'v2.0.1']:
            old = self.from_tag(tag)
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
                entry = str(root / 'aikit.py')
                self.assertEqual(json.loads(self.invoke([entry, 'product', 'status', '--json']))['status'],
                                 'inactive')
                self.assertIn('最终交付审计', self.invoke([entry, 'prompt', 'show', '40', '--short']))
                self.cmd('--rollback', ident, '--apply')
                self.assertEqual(before, snapshot(self.app))

    def test_v210_real_handoff_evidence_and_resume(self):
        self.verify_real_workspace('2.1.0')

    def test_v220_real_handoff_evidence_and_resume(self):
        self.verify_real_workspace('2.2.0')

    def verify_real_workspace(self, version):
        tag = 'v' + version
        old = self.from_tag(tag)
        for mode in ('new', 'adopt', 'sidecar'):
            with self.subTest(mode=mode):
                self.app = self.base / (tag + '-' + mode)
                if mode != 'new':
                    self.app.mkdir()
                    (self.app / 'AGENTS.md').write_text('保留项目原指令', encoding='utf-8')
                self.init(mode, old, '--require-tests')
                root = self.app / '.ai-kit' if mode == 'sidecar' else self.app
                def cli(*args):
                    return self.invoke([str(root / 'aikit.py'), *args])
                self.assertIn(tag, cli('--version'))
                # 用旧版工具真实执行一次 unittest，关联已完成任务、进行中任务和交接索引。
                suite = self.app / 'demo_tests'
                suite.mkdir()
                (suite / 'test_entry.py').write_text(
                    'import pathlib, unittest\n'
                    'class TestEntry(unittest.TestCase):\n'
                    '    def test_entry(self):\n'
                    '        self.assertTrue(pathlib.Path("AGENTS.md").is_file())\n',
                    encoding='utf-8')
                cli('task', 'T-001', '--state', '进行中', '--owner', '测试员',
                    '--next', '检查项目入口', '--apply')
                cli('task', 'T-001', '--state', '待验收', '--next', '运行入口测试', '--apply')
                receipt = cli('verify', '--task', 'T-001', '--files', 'demo_tests/test_entry.py',
                              '--run', '--', sys.executable, '-B', '-m', 'unittest',
                              'discover', '-s', 'demo_tests')
                proof = re.search('记录路径：(.+)', receipt)[1]
                cli('task', 'T-001', '--state', '已完成', '--evidence', proof,
                    '--next', '开始首个需求', '--apply')
                cli('task', 'T-002', '--state', '进行中', '--owner', '测试员',
                    '--next', '梳理需求', '--apply')
                cli('handoff', '--task', 'T-002', '--summary', '记录首个需求的核对范围',
                    '--base', '测试项目未建仓', '--files', 'ai/TASK_BOARD.md',
                    '--check', '打开任务看板', '--result', '尚未完成需求核对',
                    '--verdict', '未执行', '--next', '继续旧任务的范围核对', '--apply')
                local = root / 'ai/memory/手写记录.md'
                local.parent.mkdir(exist_ok=True)
                local.write_text('保留已有手写记录', encoding='utf-8')
                custom = root / 'prompts/05-Bug修复.md'
                if version == '2.2.0':
                    # 这个场景的发行文本保持不变。验证既有定制被保留且不会进入离线快照。
                    with custom.open('a', encoding='utf-8') as fp:
                        fp.write('\n仅此项目的私有处理规则\n')
                cli('check')

                def project_files():
                    return {k: v for k, v in snapshot(root).items()
                            if k.startswith(('ai/', 'docs/', '.ai-template/merge/')) or k in
                            {'project.yaml', '.gitignore', 'README.md', 'CHANGELOG.md'}}

                preserved = project_files()
                self.assertIn('ai/tasks/T-002/RESUME.md', preserved)
                self.assertIn(proof, preserved)
                before = snapshot(self.app)
                self.assertIn(version + ' → 2.3.0', self.cmd('--check'))
                self.assertEqual(before, snapshot(self.app))
                ident = self.apply()
                self.assertIn('v2.3.0', cli('--version'))
                for name in PANELS:
                    self.assertEqual((root / name).read_bytes(),
                                     (self.new / name).read_text(encoding='utf-8-sig').encode())
                # 正在进行的旧业务无需补做原型审批。各入口必须来自升级后的工作区。
                self.assertEqual(json.loads(cli('product', 'status', '--json'))['status'], 'inactive')
                cli('product', 'check')
                self.assertFalse((root / 'ai/product.json').exists())
                self.assertIn('最终交付审计', cli('prompt', 'list'))
                self.assertIn('继续开发', cli('prompt', 'show', '03'))
                panel = self.base / (tag + '-' + mode + '.html')
                cli('dashboard', '--output', str(panel))
                markup = panel.read_text(encoding='utf-8')
                self.assertIn('提示词中心', markup)
                self.assertIn('产品经理', markup)
                if version == '2.2.0':
                    self.assertIn('仅此项目的私有处理规则', custom.read_text(encoding='utf-8'))
                    self.assertNotIn('仅此项目的私有处理规则', markup)
                self.assertEqual(json.loads((root / META).read_text(encoding='utf-8'))['release'],
                                 '2.3.0')
                cli('check')
                self.assertIn('继续旧任务的范围核对', cli('context', '--task', 'T-002'))
                self.assertIn('无需变更', self.cmd('--check'))
                self.assertEqual(project_files(), preserved)
                self.cmd('--rollback', ident, '--apply')
                self.assertEqual(before, snapshot(self.app))
                self.assertIn(tag, cli('--version'))
                cli('check')

    def test_v223_design_upgrade_and_rollback(self):
        self.init('new', self.from_tag('v2.2.3'))
        before = snapshot(self.app)
        self.assertIn('2.2.3 → 2.3.0', self.cmd('--check'))
        ident = self.apply()
        self.assertIn('stages', self.invoke([str(self.app / 'aikit.py'), 'product', 'progress', '--json']))
        self.assertIn('prompts', self.invoke([str(self.app / 'aikit.py'), 'resume', '--json']))
        self.assertTrue((self.app / 'scripts/AI开发行为规范.md').exists())
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(before, snapshot(self.app))

    def test_v222_replaces_workbench_without_changing_business_files(self):
        self.init('new', self.from_tag('v2.2.2'))
        entry = str(self.app / 'aikit.py')
        before = snapshot(self.app)
        self.assertIn('2.2.2 → 2.3.0', self.cmd('--check'))
        ident = self.apply()
        self.assertIn('audit 核对一致性', self.invoke([entry, 'product', 'prompt', 'list']))
        self.assertIn('无需变更', self.cmd('--check'))
        self.assertEqual((self.app / 'ai/TASK_BOARD.md').read_bytes(), before['ai/TASK_BOARD.md'])
        self.cmd('--rollback', ident, '--apply')
        self.assertEqual(before, snapshot(self.app))

    def test_v221_product_upgrade_and_rollback(self):
        """旧审批、配对原型、授权状态和文档不随工具升级或复制提示词而改变。"""
        old = self.from_tag('v2.2.1')
        history = json.loads((self.new / LEGACY).read_bytes())
        # 固定 v2.2.1 真实配对算法下的最小测试样本，避免用新算法重写旧资料。
        plan, proto = self.base / 'plan.json', self.base / 'prototype.html'
        plan.write_text(json.dumps(dict(
            format='ai-kit-product/1', name='旧项目', idea='登记工作时间', audience='个人',
            pain='容易漏记', value='快速记录', business='自用', platform='桌面', constraints='本机处理',
            competition='手工登记', history=['旧项目记录'], features=[
                dict(id='F-001', name='登记', priority='P0', description='录入时长', acceptance='可以新增记录')
            ]), ensure_ascii=False), encoding='utf-8')
        proto.write_text('<!doctype html><meta name="ai-kit-plan" content="dba06e97">'
                         '<button data-feature="F-001">旧版私有演示</button>', encoding='utf-8')
        for mode, status in [('new', 'draft'), ('adopt', 'approved'), ('sidecar', 'ready')]:
            with self.subTest(mode=mode, status=status):
                self.app = self.base / ('v221-' + mode)
                if mode != 'new':
                    self.app.mkdir()
                    (self.app / 'AGENTS.md').write_text('保留业务入口', encoding='utf-8')
                self.init(mode, old)
                root = self.app / '.ai-kit' if mode == 'sidecar' else self.app
                meta = json.loads((root / META).read_bytes())
                self.assertEqual(meta['release'], '2.2.1')
                self.assertEqual(meta['managed'], history['2.0.0'] | history['2.2.1'])

                def cli(*args):
                    return self.invoke([str(root / 'aikit.py'), *args])

                cli('product', 'import', '--plan', str(plan), '--prototype', str(proto), '--apply')
                if status != 'draft':
                    cli('product', 'approve', '--revision', '1', '--reviewer', '回归样本',
                        '--confirm', '确认原型', '--apply')
                if status == 'ready':
                    cli('product', 'prepare', '--revision', '1', '--apply')

                def project_data():
                    return {k: v for k, v in snapshot(root).items()
                            if k.startswith(('docs/', 'ai/')) or k in ('project.yaml', 'README.md')}

                (root / 'docs/本轮评语.md').write_text('保留我的修改意见', encoding='utf-8')
                before, data = snapshot(self.app), project_data()
                self.assertIn('2.2.1 → 2.3.0', self.cmd('--check'))
                self.assertEqual(before, snapshot(self.app))
                ident = self.apply()
                self.assertIn('v2.3.0', cli('--version'))
                self.assertEqual(json.loads((root / META).read_bytes())['schema'], '2.0.0')
                if mode == 'adopt':
                    self.assertEqual((root / 'AGENTS.md').read_bytes(), before['AGENTS.md'])
                out = self.base / (mode + '.html')
                cli('dashboard', '--output', str(out))
                html = out.read_text(encoding='utf-8')
                self.assertNotIn('旧版私有演示', html)
                model = json.loads(html.split('id="model">', 1)[1].split('</script>', 1)[0])
                self.assertEqual((model['release'], model['product']['status']), ('2.3.0', status))
                prompts = model['productPrompts']
                self.assertEqual(set(prompts), {'create', 'revise', 'gaps', 'docs', 'audit', 'develop'})
                for phase, text in prompts.items():
                    self.assertTrue(text.strip())
                    self.assertEqual(cli('product', 'prompt', phase).strip(), text.strip())
                self.assertEqual(data, project_data())
                self.assertEqual(json.loads(cli('product', 'status', '--json'))['status'], status)
                self.cmd('--rollback', ident, '--apply')
                self.assertEqual(before, snapshot(self.app))
                self.assertEqual(json.loads(cli('product', 'status', '--json'))['status'], status)

    def test_v221_personal_prompt_module_or_panel_conflict(self):
        self.init('new', self.from_tag('v2.2.1'))
        for key in ('scripts/product_prompts.py', 'scripts/product_panel.html'):
            (self.app / key).write_bytes(b'local changes')
        before = snapshot(self.app)
        result = self.cmd('--apply', code=1)
        for key in ('scripts/product_prompts.py', 'scripts/product_panel.html'):
            self.assertIn(key, result)
        self.assertEqual(before, snapshot(self.app))
        self.assertFalse(list(self.home.iterdir()))

    def test_v220_prompt_collision_and_genuine_baseline(self):
        self.init('new', self.from_tag('v2.2.0'))
        meta = self.app / META
        orig = json.loads(meta.read_bytes())
        historical = json.loads((self.new / LEGACY).read_bytes())
        self.assertEqual(orig['managed'], historical['2.0.0'] | historical['2.2.0'])
        name = 'scripts/prompt_center.html'
        (self.app / name).write_bytes(b'personal template')
        before = snapshot(self.app)
        self.assertIn(name, self.cmd('--apply', code=1))
        self.assertEqual(before, snapshot(self.app))
        orig['managed'][name] = hashlib.sha256(b'personal template').hexdigest()
        meta.write_text(json.dumps(orig), encoding='utf-8')
        self.cmd('--apply', code=2)
        self.assertEqual((self.app / name).read_bytes(), b'personal template')
        self.assertFalse(list(self.home.iterdir()))

    def test_v210_genuine_baseline_and_conflict(self):
        self.init('new', self.from_tag('v2.1.0'))
        path = self.app / META
        original = path.read_bytes()
        custom = b'# locally customized'
        (self.app / 'scripts/upgrade.py').write_bytes(custom)
        before = snapshot(self.app)
        self.assertIn('scripts/upgrade.py', self.cmd('--apply', code=1))
        self.assertEqual(before, snapshot(self.app))
        meta = json.loads(original)
        meta['managed']['scripts/upgrade.py'] = hashlib.sha256(custom).hexdigest()
        path.write_text(json.dumps(meta), encoding='utf-8')
        self.cmd('--apply', code=2)
        path.unlink()
        self.cmd('--apply', code=2)
        self.assertEqual((self.app / 'scripts/upgrade.py').read_bytes(), custom)
        self.assertFalse(list(self.home.iterdir()))


if __name__ == '__main__':
    unittest.main()
