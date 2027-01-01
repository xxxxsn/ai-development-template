"""在隔离主目录和临时母版验证偏好、记忆、恢复及接入，绝不触碰实际用户配置。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'scripts/distribution.json'
PREFS = 'ai/memory/USER_PREFERENCES.md'
SIX = {'PROJECT_MEMORY.md', 'BUSINESS_MEMORY.md', 'TECHNICAL_MEMORY.md',
       'ERROR_MEMORY.md', 'LESSONS_LEARNED.md', 'USER_PREFERENCES.md'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


@unittest.skipUnless((ROOT / MANIFEST).is_file(), '需要包含分发清单的母版')
class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='ai-knowledge-')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / '本机'
        self.home.mkdir()
        self.private = self.home / '.ai-kit/preferences.json'
        self.kit = self.base / '临时母版'
        self.app = self.base / '新 项目'
        # 只复制清单与脚本。并行开发中的新脚本在此临时副本重算散列。
        names = set(read_json(ROOT / MANIFEST)) | {'aikit.py'}
        names.update(f.relative_to(ROOT).as_posix() for f in (ROOT / 'scripts').rglob('*.py'))
        manifest = {}
        for name in sorted(names - {MANIFEST}):
            dest = self.kit / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, dest)
            manifest[name] = hashlib.sha256(dest.read_text(encoding='utf-8-sig').encode()).hexdigest()
        (self.kit / MANIFEST).write_text(json.dumps(manifest), encoding='utf-8')

    def invoke(self, *args, folder=None, home=None, code=0):
        env = dict(os.environ, HOME=str(home or self.home), USERPROFILE=str(home or self.home),
                   PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
        run = subprocess.run([sys.executable, '-B', str((folder or self.kit) / 'aikit.py'), *map(str, args)],
                             cwd=self.base, capture_output=True, encoding='utf-8', env=env, timeout=30)
        output = run.stdout + run.stderr
        self.assertNotIn('Traceback', output)
        self.assertNotIn('FAKEVALUE', output)
        self.assertEqual(code, run.returncode, output)
        return run.stdout

    def create(self, *options, target=None):
        target = target or self.app
        self.invoke('init', '--target', target, '--name', '临时项目', '--code', 'temp-kit', *options, '--apply')
        return target

    def save(self, *settings):
        self.invoke('preferences', 'set', *settings, '--apply')

    def show(self, folder, **options):
        return json.loads(self.invoke('preferences', 'show', '--project', '--json', folder=folder, **options))

    def test_local_preview_selective_import_and_separate_unset(self):
        self.invoke('preferences', 'set', 'language=en', 'unit_tests=true')
        self.assertFalse(self.private.exists())
        self.save('language=en', 'unit_tests=true', 'documentation=标准')
        self.assertEqual({'language': 'en', 'unit_tests': True, 'documentation': '标准'}, read_json(self.private))
        if os.name == 'posix':
            self.assertEqual(0o600, self.private.stat().st_mode & 0o777)
        self.create()
        self.assertEqual({}, self.show(self.app))
        original = (self.app / 'project.yaml').read_bytes()
        self.invoke('preferences', 'import', 'unit_tests', 'unit_tests', '--apply', folder=self.app, code=2)
        self.invoke('preferences', 'import', 'unit_tests', folder=self.app)
        self.assertEqual({}, self.show(self.app))
        self.invoke('preferences', 'import', 'unit_tests', 'language', '--apply', folder=self.app)
        self.assertEqual({'unit_tests': True, 'language': 'en'}, self.show(self.app))
        self.invoke('preferences', 'unset', 'language', '--project', '--apply', folder=self.app)
        self.assertEqual({'unit_tests': True}, self.show(self.app))
        self.assertIn('language', read_json(self.private))
        self.invoke('preferences', 'unset', 'unit_tests', '--apply')
        self.assertNotIn('unit_tests', read_json(self.private))
        self.assertEqual({'unit_tests': True}, self.show(self.app))
        self.assertEqual(original, (self.app / 'project.yaml').read_bytes())
        # 一台没有本机偏好的新电脑，只恢复项目主动共享的字段。
        other = self.base / '另一台'
        other.mkdir()
        self.assertEqual({'unit_tests': True}, self.show(self.app, home=other))
        self.assertEqual({}, json.loads(self.invoke('preferences', 'show', '--json', home=other)))
        self.assertFalse((other / '.ai-kit').exists())

    def test_defaults_technology_mapping_cli_and_existing_config_priority(self):
        self.save('language=en', 'comment_language=ja', 'stack=java,spring-boot,kotlin,typescript,vue3,vite',
                  'update_handoff=false', 'update_progress=false', 'unit_tests=false', 'db_comments=false')
        self.create('--use-preferences')
        cfg = read_json(self.app / 'project.yaml')
        self.assertEqual(['java', 'spring-boot', 'vue3'], cfg['technology']['standards'])
        self.assertEqual(('英文', '日文'), (cfg['ai']['response_language'], cfg['ai']['comment_language']))
        self.assertFalse(cfg['ai']['auto_generate_handoff'])
        self.assertFalse(cfg['ai']['auto_update_progress'])
        self.assertTrue(cfg['development']['test_required'])
        self.assertTrue(cfg['development']['database_comment_required'])
        self.assertIn('kotlin', self.show(self.app)['stack'])
        project = self.create('--profile', 'operations-ui', '--use-preferences', target=self.base / '示例配置')
        config = read_json(project / 'project.yaml')
        self.assertEqual(['react'], config['technology']['standards'])
        self.assertEqual('中文', config['ai']['response_language'])
        self.assertTrue(config['ai']['auto_generate_handoff'])
        explicit = self.create('--config', self.kit / 'examples/operations-ui.yaml',
                               '--use-preferences', '--stack', 'python', target=self.base / '命令行优先')
        self.assertEqual(['python'], read_json(explicit / 'project.yaml')['technology']['standards'])

    def test_invalid_duplicate_and_protected_stores(self):
        for invalid in [('language=en', 'language=ja'), ('stack=java,java',), ('stack=FAKEVALUE',),
                        ('unit_tests=yes',), ('documentation=FAKEVALUE',), ('api_key=FAKEVALUE',)]:
            self.invoke('preferences', 'set', *invalid, '--apply', code=2)
        self.assertFalse(self.private.exists())
        self.invoke('preferences', 'set', 'language=en', '--apply', home=self.kit, code=2)
        (self.home / '.git').mkdir()
        self.invoke('preferences', 'set', 'language=en', '--apply', code=2)
        self.assertFalse(self.private.exists())
        (self.home / '.git').rmdir()
        self.private.parent.mkdir()
        for text in ('{"language":"en","language":"ja"}', '{"secret":"FAKEVALUE"}', ' ' * 17000):
            self.private.write_text(text, encoding='utf-8')
            self.invoke('preferences', 'show', '--json', code=2)
            self.assertEqual(text, self.private.read_text(encoding='utf-8'))
        # 默认初始化与恢复不读取损坏的本机配置。
        self.create()
        self.invoke('context', '--task', 'T-001', folder=self.app)
        self.assertEqual({}, self.show(self.app))
        self.invoke('init', '--target', self.base / '拒绝导入', '--use-preferences', code=2)

    def test_local_link_protection(self):
        self.private.parent.mkdir()
        outside = self.base / 'outside.json'
        outside.write_text('{"language":"en"}')
        try:
            self.private.symlink_to(outside)
        except OSError:
            self.skipTest('系统未开放符号链接')
        self.invoke('preferences', 'set', 'language=ja', '--apply', code=2)
        self.assertEqual({'language': 'en'}, read_json(outside))
        self.private.unlink()
        try:
            os.link(outside, self.private)
        except OSError:
            self.skipTest('文件系统没有可用硬链接')
        self.invoke('preferences', 'show', code=2)

    def test_six_indices_task_search_and_context_recovery(self):
        self.save('documentation=详细')
        self.create('--use-preferences')
        self.assertEqual(SIX, {x.name for x in (self.app / 'ai/memory').iterdir()})
        board_before = (self.app / 'ai/TASK_BOARD.md').read_bytes()
        for kind, task, value in (('project', None, '共同目标线索'), ('business', 'T-001', '预约边界规则'),
                                  ('technical', 'T-002', '其他任务设计'), ('error', 'T-002', '另一个故障'),
                                  ('lesson', 'T-001', '稳定复验经验')):
            action = ['memory', 'add', '--kind', kind, '--source', 'ai/PROJECT_CONTEXT.md', '--text', value]
            if task:
                action += ['--task', task]
            self.invoke(*action, '--apply', folder=self.app)
        all_rows = json.loads(self.invoke('memory', 'list', '--json', folder=self.app))
        self.assertEqual(6, len({r['文件'] for r in all_rows}))
        filtered = self.invoke('memory', 'list', '--task', 'T-001', '--json', folder=self.app)
        self.assertIn('共同目标线索', filtered)
        self.assertIn('预约边界规则', filtered)
        self.assertNotIn('其他任务设计', filtered)
        self.assertNotIn('另一个故障', filtered)
        result = self.invoke('memory', 'search', '边界', '--kind', 'business', '--json', folder=self.app)
        self.assertEqual(1, len(json.loads(result)))
        core = self.invoke('context', '--task', 'T-001', '--level', 'core', folder=self.app)
        self.assertIn('详细', core)
        self.assertNotIn('预约边界规则', core)
        task = self.invoke('context', '--task', 'T-001', '--level', 'task', folder=self.app)
        self.assertIn('预约边界规则', task)
        self.assertNotIn('另一个故障', task)
        history = self.invoke('history', '--task', 'T-002', folder=self.app)
        self.assertIn('其他任务设计', history)
        self.assertNotIn('预约边界规则', history)
        self.assertEqual(board_before, (self.app / 'ai/TASK_BOARD.md').read_bytes())

    def test_old_workspace_backfill_and_custom_content(self):
        self.create()
        folder = self.app / 'ai/memory'
        shutil.rmtree(folder)
        self.invoke('memory', 'init', folder=self.app)
        self.assertFalse(folder.exists())
        folder.mkdir()
        manual = folder / 'PROJECT_MEMORY.md'
        manual.write_text('# 由项目组维护', encoding='utf-8')
        self.invoke('memory', 'init', '--apply', folder=self.app)
        self.assertEqual(SIX, {x.name for x in folder.iterdir()})
        self.invoke('memory', 'init', '--apply', folder=self.app)
        self.invoke('memory', 'add', '--kind', 'project', '--text', '不得覆盖', '--source',
                    'ai/PROJECT_CONTEXT.md', '--apply', folder=self.app, code=2)
        self.assertEqual('# 由项目组维护', manual.read_text(encoding='utf-8'))
        prefs = self.app / PREFS
        self.save('language=ja')
        for raw in ('手工偏好记录', prefs.read_text(encoding='utf-8') + '\n<!-- PREFERENCES -->'):
            prefs.write_text(raw, encoding='utf-8')
            self.invoke('preferences', 'import', 'language', '--apply', folder=self.app, code=2)
            self.assertEqual(raw, prefs.read_text(encoding='utf-8'))
        self.invoke('memory', 'init', '--apply', code=2)

    def test_sidecar_and_reused_files(self):
        self.save('language=ja', 'stack=java,gradle')
        self.app.mkdir()
        original = self.app / 'README.md'
        original.write_text('原项目', encoding='utf-8')
        self.create('--mode', 'sidecar', '--use-preferences')
        side = self.app / '.ai-kit'
        self.assertEqual('中文', read_json(side / 'project.yaml')['ai']['response_language'])
        self.assertEqual('ja', self.show(side)['language'])
        self.invoke('memory', 'add', '--kind', 'technical', '--task', 'T-001', '--source',
                    'ai/DECISIONS.md', '--text', '独立目录核对', '--apply', '--root', self.app)
        self.assertIn('独立目录核对', self.invoke('memory', 'list', folder=side))
        self.assertFalse((self.app / 'ai').exists())
        self.assertEqual('原项目', original.read_text(encoding='utf-8'))
        old = self.base / '有重名文件'
        dest = old / PREFS
        dest.parent.mkdir(parents=True)
        dest.write_text('保留项目原文', encoding='utf-8')
        self.invoke('init', '--mode', 'adopt', '--target', old, '--name', '不覆盖', '--apply', code=2)
        self.assertFalse((old / 'aikit.py').exists())
        self.assertEqual('保留项目原文', dest.read_text(encoding='utf-8'))

    def test_nested_document_and_duplicate_memory(self):
        self.create()
        origin = 'docs/02-features/预约/业务边界说明.md'
        doc = self.app / origin
        doc.parent.mkdir(parents=True)
        doc.write_text('# 业务边界\n\n具体验证应以预约规则为准。', encoding='utf-8')
        action = ['memory', 'add', '--kind', 'business', '--task', 'T-001',
                  '--text', '具体验证应以预约规则为准', '--apply', '--source']
        self.invoke(*action, origin, folder=self.app)
        notes = self.app / 'ai/memory/BUSINESS_MEMORY.md'
        before = notes.read_text(encoding='utf-8')
        self.assertIn(origin, before)
        self.invoke(*action, origin, folder=self.app, code=2)
        (self.app / 'docs/目录.md').mkdir()
        for invalid in ('docs/目录.md', 'docs/../../other.md', 'docs/02-features/预约/不存在.md',
                        'docs/02-features/预约/../预约/业务边界说明.md', 'docs/02-features/预约/说明.pdf'):
            self.invoke(*action, invalid, folder=self.app, code=2)
        self.assertEqual(before, notes.read_text(encoding='utf-8'))
        alias = doc.parent / '别名.md'
        try:
            alias.symlink_to(doc)
        except OSError:
            return
        self.invoke(*action, alias.relative_to(self.app).as_posix(), folder=self.app, code=2)
        self.assertEqual(before, notes.read_text(encoding='utf-8'))

    def test_block_sensitive_or_invalid_memory_and_preview(self):
        self.create()
        page = self.app / 'ai/memory/ERROR_MEMORY.md'
        before = page.read_bytes()
        action = ['memory', 'add', '--kind', 'error']
        self.invoke(*action, '--source', 'ai/KNOWN_ISSUES.md', '--text', '先核对故障来源', folder=self.app)
        for secret in ('password=FAKEVALUE', 'token:FAKEVALUE', '密钥：FAKEVALUE', 'ghp_FAKEVALUE',
                       'api_key=FAKEVALUE', 'Authorization: Bearer FAKEVALUE', '密码：FAKEVALUE',
                       'https://user:FAKEVALUE@example.invalid'):
            self.invoke(*action, '--text', secret, '--source', 'ai/KNOWN_ISSUES.md',
                        '--apply', folder=self.app, code=2)
        for source in ('ai/memory/PROJECT_MEMORY.md', '../outside.md', 'abc.md', 'aikit.py'):
            self.invoke(*action, '--text', '测试', '--source', source, '--apply', folder=self.app, code=2)
        self.invoke('memory', 'list', '--task', 'T-999', folder=self.app, code=2)
        self.assertEqual(before, page.read_bytes())


if __name__ == '__main__':
    unittest.main()
