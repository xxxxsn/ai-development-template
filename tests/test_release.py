"""离线核对发行文件和发布保护。不使用用户 Git 配置、网络、令牌或真实仓库写入。"""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'maintainers'))
try:
    import release
    import sync_readmes as sync
finally:
    sys.path.pop(0)

SHA = 'a' * 40
TAG = 'v2.3.0'


class FakeAPI:
    repo = 'example/project'

    def __init__(self):
        self.main = SHA
        self.tag = None
        self.run = dict(head_sha=SHA, head_branch='main', head_repository={'full_name': self.repo},
                        event='push', id=5, status='completed', conclusion='success')
        self.jobs = [dict(name=k, status='completed', conclusion='success', head_sha=SHA)
                     for k in sorted(release.MATRIX)]
        self.writes = []
        self.incomplete = False

    def call(self, path, method='GET', body=None, **kwargs):
        if method != 'GET':
            self.writes.append((method, path, body))
        if path == 'git/ref/heads/main':
            return {'object': {'sha': self.main}}
        if path == 'git/ref/tags/' + TAG:
            return self.tag
        if path == 'releases/tags/' + TAG:
            return None
        if path.startswith('actions/workflows/check.yml/runs?'):
            return {'workflow_runs': [self.run]}
        if path.startswith('actions/runs/5/jobs?'):
            return {'jobs': self.jobs}
        if path == 'git/refs' and method == 'POST':
            self.tag = {'object': {'sha': body['sha']}}
            return self.tag
        if path == 'releases' and method == 'POST':
            return {'id': 18, **body}
        if path.startswith('releases/18/assets?name='):
            return {'name': path.split('=')[1], 'size': 0 if self.incomplete else len(body),
                    'state': 'uploaded', 'digest': 'sha256:' + hashlib.sha256(body).hexdigest()}
        if path == 'releases/18' and method == 'PATCH':
            return {'tag_name': TAG, **body}
        raise AssertionError('未预期的请求 ' + path)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        context = redirect_stdout(self.log)
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def fixture(self):
        work = tempfile.TemporaryDirectory(prefix='template-tests-')
        self.addCleanup(work.cleanup)
        root = Path(work.name).resolve() / '临时母版'
        shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns('.git', '__pycache__', '.venv'))
        (root / 'README.md').write_text('# AI 通用开发模板 v2.3.0\n\n'
            '[中文](scripts/升级与回滚.md) [锚点](#a) [地址](https://example.org/)\n',
            encoding='utf-8')
        (root / 'CHANGELOG.md').write_text(
            '## [v2.3.0](https://github.com/example/project/releases/tag/v2.3.0) · 本次\n'
            '参见[文档](README.md)。\n## [旧版](旧版)\n历史版本\n', encoding='utf-8')
        sync.synchronize(root, apply=True, refresh=True)
        return root

    def test_actual_repository_sync_and_manifest(self):
        tag, _ = release.local_check(ROOT)
        self.assertTrue(release.TAG.fullmatch(tag))
        files = json.loads(sync.read(ROOT / sync.MANIFEST))
        self.assertEqual(tag, TAG)
        self.assertEqual({k for k in files if k.lower().endswith(('.html', '.htm'))},
                         {'scripts/dashboard.html', 'scripts/prompt_center.html', 'scripts/product_panel.html'})
        self.assertEqual(len([k for k in files if k.startswith('prompts/') and
                              Path(k).name[:2].isdigit() and k.endswith('.md')]), 40)
        self.assertIn('scripts/LICENSE.md', files)
        self.assertIn('scripts/product_prompts.py', files)
        for name in ('design.py', 'resume.py', 'AI开发行为规范.md', '需求变更管理规范.md',
                     '产品原型版本管理规范.md', 'AI上下文恢复与迁移指南.md', 'AI开发质量审计与交付标准.md'):
            self.assertIn('scripts/' + name, files)
        self.assertTrue(all(x not in files for x in ('LICENSE', 'README_EN.md', sync.MIRROR,
                        'SUPPORT.md', 'SECURITY.md', 'CONTRIBUTING.md', 'ROADMAP.md')))
        self.assertFalse(any(k.startswith(('tests/', '.github/', 'maintainers/')) for k in files))

    def test_no_git_zip_and_mirror(self):
        root = self.fixture()
        self.assertFalse((root / '.git').exists())
        self.assertEqual((TAG, '参见[文档](README.md)。'), release.local_check(root, TAG))
        mirror = sync.read(root / sync.MIRROR)
        self.assertIn('](../scripts/升级与回滚.md)', mirror)
        self.assertIn('](#a)', mirror)
        self.assertIn('](https://example.org/)', mirror)
        (root / sync.MIRROR).write_text('变更', encoding='utf-8')
        with self.assertRaises(ValueError):
            sync.synchronize(root)
        self.assertEqual(sync.read(root / sync.MIRROR), '变更')
        sync.synchronize(root, apply=True)
        self.assertEqual(sync.read(root / sync.MIRROR), mirror)
        (root / 'README.md').write_text('[失效](不存在.md)', encoding='utf-8')
        with self.assertRaises(ValueError):
            sync.synchronize(root, apply=True)

    def test_missing_unexpected_and_changed_files(self):
        root = self.fixture()
        original = json.loads(sync.read(root / sync.MANIFEST))
        for key in ('scripts/kit.py', 'maintainers/release.py', 'scripts/distribution.json'):
            modified = original.copy()
            if key in modified:
                modified.pop(key)
            else:
                modified[key] = '0' * 64
            (root / sync.MANIFEST).write_text(json.dumps(modified), encoding='utf-8')
            with self.assertRaises(ValueError):
                sync.synchronize(root, apply=True)
        sync.synchronize(root, apply=True, refresh=True)
        (root / 'scripts/kit.py').write_text('已修改', encoding='utf-8')
        with self.assertRaises(ValueError):
            release.local_check(root)

    def test_panel_templates_are_required_and_prototypes_are_excluded(self):
        root = self.fixture()
        for name in ('scripts/private.html', 'scripts/local.htm', 'docs/03-prototype/draft.html'):
            (root / name).write_text('未审核的个人原型', encoding='utf-8')
        before = sync.read(root / sync.MANIFEST)
        sync.synchronize(root, apply=True, refresh=True)
        self.assertEqual(sync.read(root / sync.MANIFEST), before)
        for name in ('scripts/prompt_center.html', 'scripts/product_panel.html', 'scripts/product_prompts.py'):
            page = root / name
            contents = page.read_bytes()
            page.unlink()
            with self.assertRaises(ValueError):
                sync.synchronize(root, apply=True, refresh=True)
            self.assertEqual(sync.read(root / sync.MANIFEST), before)
            page.write_bytes(contents)

    def test_versions_and_manual_trigger(self):
        root = self.fixture()
        for invalid in ('v2.2', 'v2.1.0', 'v2.2.0', 'v2.2.1', 'v2.2.2', 'v2.2.3', 'v2.3.0\n', 'v02.3.0', 'v2.3.0 --help', '$(exit)'):
            with self.assertRaises(ValueError):
                release.local_check(root, invalid)
        (root / 'CHANGELOG.md').write_text('## 其他版本\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            release.local_check(root, TAG)
        env = dict(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='workflow_dispatch',
                   GITHUB_REF='refs/heads/main', GITHUB_REPOSITORY='example/project',
                   GITHUB_SHA=SHA, GH_TOKEN='test', RELEASE_TAG=TAG)
        self.assertEqual(release.context(env, False), ('example/project', SHA))
        with self.assertRaises(ValueError):
            release.context(env, True)
        env['PUBLISH_CONFIRMED'] = 'true'
        for key in ('GITHUB_EVENT_NAME', 'GITHUB_REF', 'GITHUB_SHA'):
            with self.assertRaises(ValueError):
                release.context({**env, key: 'untrusted'}, True)
        self.assertEqual(release.context(env, True), ('example/project', SHA))

    def test_ci_requires_four_same_commit_jobs_and_free_tag(self):
        self.assertEqual(len(release.MATRIX), 4)
        api = FakeAPI()
        release.preflight(api, SHA, TAG)
        self.assertFalse(api.writes)
        for change in [lambda a: setattr(a, 'main', 'c' * 40), lambda a: setattr(a, 'tag', {}),
                       lambda a: a.jobs.pop(), lambda a: a.jobs[0].update(conclusion='skipped'),
                       lambda a: a.jobs[0].update(head_sha='d' * 40),
                       lambda a: a.run.update(status='in_progress'),
                       lambda a: a.run.update(event='pull_request'),
                       lambda a: a.run.update(head_repository={'full_name': 'fork/project'})]:
            api = FakeAPI()
            change(api)
            with self.assertRaises(ValueError):
                release.preflight(api, SHA, TAG)
            self.assertFalse(api.writes)

    def test_archived_zip_and_draft_upload_order(self):
        root = self.fixture()
        blob = io.BytesIO()
        with zipfile.ZipFile(blob, 'w') as z:
            for file in root.rglob('*'):
                if file.is_file():
                    z.write(file, 'ai-development-template-2.3.0/' + file.relative_to(root).as_posix())
        with patch.object(release.subprocess, 'check_output',
                          side_effect=[SHA.encode(), b'', blob.getvalue()]):
            raw = release.archive(root, SHA, TAG)
        api = FakeAPI()
        release.publish(api, SHA, TAG, '[首页](README.md)', raw)
        self.assertEqual([m for m, _, _ in api.writes], ['POST'] * 4 + ['PATCH'])
        self.assertEqual(api.writes[0][2], {'ref': 'refs/tags/' + TAG, 'sha': SHA})
        self.assertTrue(api.writes[1][2]['draft'])
        self.assertIn('/blob/v2.3.0/README.md', api.writes[1][2]['body'])
        self.assertEqual(api.writes[2][2], raw)
        self.assertEqual(api.writes[3][2].decode(), hashlib.sha256(raw).hexdigest() +
                         '  ai-development-template-v2.3.0.zip\n')
        self.assertFalse(api.writes[4][2]['draft'])
        bad = FakeAPI()
        bad.incomplete = True
        with self.assertRaises(ValueError):
            release.publish(bad, SHA, TAG, '测试', raw)
        self.assertNotIn('PATCH', [m for m, _, _ in bad.writes])


if __name__ == '__main__':
    unittest.main()
