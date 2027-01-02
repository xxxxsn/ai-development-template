"""在临时目录建立两个克隆和一个本地裸仓库；不访问外网、不读取用户 Git 配置。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which('git')


@unittest.skipUnless(GIT, '此测试需要 Git 命令行')
class DoctorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='kit-doctor-')
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.orig = self.temp / '旧机 空间'
        self.orig.mkdir()
        self.bare = self.temp / 'private-mirror.git'
        self.clone = self.temp / '新机'
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_ALLOW_PROTOCOL='file', HOME=str(self.temp), USERPROFILE=str(self.temp),
                        XDG_CONFIG_HOME=str(self.temp), GIT_TERMINAL_PROMPT='0',
                        GIT_AUTHOR_NAME='test', GIT_AUTHOR_EMAIL='test@example.invalid',
                        GIT_COMMITTER_NAME='test', GIT_COMMITTER_EMAIL='test@example.invalid',
                        PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')

    def git(self, folder, *args):
        return subprocess.check_output([GIT, *map(str, args)], cwd=folder, env=self.env,
                                       encoding='utf-8', stderr=subprocess.STDOUT, timeout=20).strip()

    def copy_workspace(self, sidecar=False):
        folder = self.orig / '.ai-kit' if sidecar else self.orig
        for sub in ('ai', 'docs', 'scripts'):
            shutil.copytree(ROOT / sub, folder / sub, ignore=shutil.ignore_patterns('__pycache__', 'distribution.json'))
        for f in ['AGENTS.md', 'CLAUDE.md', 'project.yaml']:
            shutil.copyfile(ROOT / f, folder / f)
        (self.orig / '功能.py').write_text('raise Exception("业务代码绝不能由体检运行")\n', encoding='utf-8')
        (self.orig / '.gitignore').write_text('.env\nunused.ts\nignored/\n', encoding='utf-8')
        return folder

    def setup_git(self, sidecar=False):
        folder = self.copy_workspace(sidecar)
        self.git(self.temp, 'init', '--bare', self.bare)
        self.git(self.orig, 'init')
        self.git(self.orig, 'symbolic-ref', 'HEAD', 'refs/heads/topic')
        self.git(self.orig, 'add', '.')
        self.git(self.orig, 'commit', '-m', 'start')
        self.git(self.orig, 'remote', 'add', 'upstream', self.bare)
        self.git(self.orig, 'push', '-u', 'upstream', 'topic')
        self.git(self.temp, 'clone', '-b', 'topic', self.bare, self.clone)
        return folder

    def check(self, location, *args, code=0):
        p = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts/doctor.py'), '--root',
                            str(location), '--json', *map(str, args)], cwd=self.temp, env=self.env,
                           encoding='utf-8', capture_output=True, timeout=30)
        self.assertEqual(code, p.returncode, p.stdout+p.stderr)
        self.assertNotIn('private-mirror', p.stdout+p.stderr)
        self.assertNotIn('FAKEVALUE', p.stdout+p.stderr)
        self.assertNotIn('Traceback', p.stdout+p.stderr)
        return json.loads(p.stdout)

    def test_ignored_review_is_visible_and_new_clone_cannot_lose_it_silently(self):
        self.setup_git()
        # 本机排除只影响工作区，HEAD 仍相同。它模拟旧版会漏报的真实换机路径。
        with (self.orig / '.git/info/exclude').open('a', encoding='utf-8') as f:
            f.write('\nai/product.json\n')
        subprocess.check_call([sys.executable, '-B', str(ROOT / 'scripts/product.py'), 'begin',
                               '--idea', 'FAKEVALUE', '--root', str(self.orig), '--apply'],
                              env=self.env, cwd=self.temp, stdout=subprocess.DEVNULL)
        snap = self.temp / 'handoff.json'
        old = self.check(self.orig, '--export', snap)
        self.assertFalse(old['git']['dirty'])
        self.assertIn('ai/product.json', {i['path'] for i in old['git']['missing']})
        self.assertEqual('warn', old['status'])
        self.check(self.orig, '--strict', code=1)
        report = self.check(self.clone, '--compare', snap, code=1)
        self.assertEqual(old['git']['head'], report['git']['head'])
        self.assertIn('product_hash', report['comparison']['different_fields'])
        snapshot = snap.read_text(encoding='utf-8')
        self.assertNotIn('FAKEVALUE', snapshot)
        self.assertNotIn('product.json', snapshot)
        self.assertEqual(json.loads(snapshot)['schema'], 2)
        shutil.copy(self.orig/'ai/product.json', self.clone/'ai/product.json')
        self.assertNotIn('product_hash', self.check(self.clone, '--compare', snap)['comparison']['different_fields'])
        (self.clone/'ai/product.json').write_text('{', encoding='utf-8')
        self.assertIsNone(self.check(self.clone, code=1)['environment']['product_hash'])

    def test_product_history_reports_and_sidecar_deletions(self):
        side = self.setup_git(True)
        docs = ['docs/00-project/design/local/v001/0002-gaps.md', 'docs/03-prototype/dist/初稿.html',
                'docs/00-project/product/历史/API.md', 'docs/00-project/product/历史/approval.json',
                '非默认目录/设计.md']
        with (self.orig / '.git/info/exclude').open('a', encoding='utf-8') as f:
            f.write('\n.ai-kit/' + docs[0] + '\n')
            for path in docs[1:]:
                (side / path).parent.mkdir(parents=True, exist_ok=True)
                (side / path).write_bytes(b'FAKEVALUE\r\n')
                f.write('\n.ai-kit/' + path + '\n')
        for stage_args in [('create', '--file', docs[1]), ('gaps', '--file', docs[2], '--issues', '0'),
                           ('docs', '--file', docs[-1], '--confirm', '确认原型')]:
            subprocess.check_call([sys.executable, '-B', str(ROOT / 'scripts/product.py'), 'record',
                                   *stage_args, '--version', 'v001', '--root', str(side), '--apply'],
                                  env=self.env, cwd=self.temp, stdout=subprocess.DEVNULL)
        index = (side / 'ai/design.json').read_bytes()
        snap = self.temp / 'move.json'
        report = self.check(self.orig, '--export', snap)
        self.assertTrue({'.ai-kit/' + p for p in docs} <= {i['path'] for i in report['git']['missing']})
        self.assertNotIn('漏项', snap.read_text(encoding='utf-8'))
        for path in docs:
            (side / path).write_bytes(b'FAKEVALUE\n')
        self.assertEqual([], self.check(side, '--compare', snap)['comparison']['different_fields'])
        self.git(self.orig, 'add', '-f', *('.ai-kit/' + p for p in docs))
        self.git(self.orig, 'commit', '-m', 'sample evidence')
        (side / 'ai/design.json').unlink()
        self.assertIsNone(self.check(side, code=1)['environment']['product_hash'])
        (side / 'ai/design.json').write_bytes(index)
        (side / docs[0]).unlink()
        info = self.check(side, code=1)
        self.assertIn('.ai-kit/' + docs[0], {i['path'] for i in info['git']['missing']})

    def test_snapshot_legacy_and_product_validation(self):
        self.setup_git()
        snap = self.temp / 'old.json'
        self.check(self.orig, '--export', snap)
        data = json.loads(snap.read_text(encoding='utf-8'))
        data['product_hash'] = 'FAKEVALUE'
        snap.write_text(json.dumps(data), encoding='utf-8')
        self.check(self.clone, '--compare', snap, code=2)
        data['product_hash'] = None
        snap.write_text(json.dumps(data), encoding='utf-8')
        self.check(self.clone, '--compare', snap, code=1)
        data['schema'] = 1
        del data['product_hash']
        snap.write_text(json.dumps(data), encoding='utf-8')
        self.assertIn('旧快照', ''.join(self.check(self.clone, '--compare', snap)['warnings']))
        (self.orig / 'ai/design.json').write_text('{', encoding='utf-8')
        self.assertIsNone(self.check(self.orig, code=1)['environment']['product_hash'])

    def test_local_remote_stale_diverged_and_old_commit(self):
        self.setup_git()
        base = self.git(self.orig, 'rev-parse', 'HEAD')
        snapshot = self.temp / 'old.json'
        r = self.check(self.orig, '--export', snapshot, '--expect', base)
        self.assertEqual('exact', r['git']['expected'])
        self.assertEqual('equal', r['git']['state'])
        self.assertFalse(r['git']['dirty'])
        self.assertEqual('not_requested', r['git']['remote'])
        self.assertEqual('upstream/topic', r['git']['upstream'])
        self.git(self.orig, 'commit', '--allow-empty', '-m', 'left')
        left = self.git(self.orig, 'rev-parse', 'HEAD')
        g = self.check(self.orig, '--expect', base[:10], '--remote')['git']
        self.assertEqual(('ancestor', 'ahead', 1, 0, 'different'),
                         (g['expected'], g['state'], g['ahead'], g['behind'], g['remote']))
        self.git(self.orig, 'push')
        # 没有 fetch，实时上游已变化，本地引用仍然一致。体检不能篡改本地引用。
        g = self.check(self.clone, '--remote', '--expect', left, code=1)['git']
        self.assertEqual('equal', g['state'])
        self.assertEqual('different', g['remote'])
        self.assertEqual(base, self.git(self.clone, 'rev-parse', '@{upstream}'))
        self.git(self.clone, 'fetch', 'origin')
        self.assertEqual('behind', self.check(self.clone, '--strict', code=1)['git']['state'])
        self.git(self.clone, 'commit', '--allow-empty', '-m', 'right')
        r = self.check(self.clone, '--expect', left, '--compare', snapshot, code=1)
        g = r['git']
        self.assertEqual(('diverged', 1, 1, 'missing_or_unknown'),
                         (g['state'], g['ahead'], g['behind'], g['expected']))
        self.assertIn('head', r['comparison']['different_fields'])
        self.assertEqual('equal', self.check(self.orig, '--remote')['git']['remote'])

    def test_sidecar_missing_ignored_and_dirty(self):
        side = self.setup_git(True)
        (side / 'ai/HANDOFF.md').write_text('会话中断', encoding='utf-8')
        (self.orig / 'unused.ts').write_text('ignored')
        (self.orig / 'pnpm-lock.yaml').write_text('lockfileVersion: 9')
        self.git(self.orig, 'add', 'pnpm-lock.yaml')
        (self.orig / 'scratch.py').write_text('new')
        (side / 'ai/sessions/proof.md').write_text('proof')
        before = self.git(self.orig, 'status', '--porcelain')
        r = self.check(self.orig)
        self.assertTrue(r['environment']['sidecar'])
        self.assertEqual(r['git'], self.check(side)['git'])
        g = r['git']
        self.assertEqual((1, 1, 2), (g['staged'], g['unstaged'], g['untracked']))
        gaps = {x['path'] for x in g['missing']}
        self.assertTrue({'unused.ts', 'pnpm-lock.yaml', 'scratch.py', '.ai-kit/ai/HANDOFF.md',
                         '.ai-kit/ai/sessions/proof.md'} <= gaps)
        self.assertEqual(before, self.git(self.orig, 'status', '--porcelain'))
        (side / 'ai/TASK_BOARD.md').unlink()
        self.assertTrue(self.check(self.orig, code=1)['errors'])

    def test_ignored_optional_files_and_deleted_lock(self):
        side = self.setup_git(True)
        paths = ('.ai-template/baseline.json', 'ai/quality.json', 'ai/tasks/T-001/RESUME.md')
        lock = self.orig / 'yarn.lock'
        lock.write_text('old')
        self.git(self.orig, 'add', 'yarn.lock')
        self.git(self.orig, 'commit', '-m', 'saved lock')
        lock.unlink()
        with (self.orig / '.gitignore').open('a', encoding='utf-8') as f:
            for name in paths:
                f.write('.ai-kit/' + name + '\n')
                (side / name).parent.mkdir(parents=True, exist_ok=True)
                (side / name).write_text('FAKEVALUE')
        result = self.check(self.orig)
        missing = {x['path'] for x in result['git']['missing']}
        self.assertTrue({'.ai-kit/' + name for name in paths} <= missing)
        self.assertIn('yarn.lock', missing)

    def test_untracked_evidence_and_missing_referenced_source(self):
        self.setup_git()
        (self.orig / 'ai/HANDOFF.md').write_text('最近记录：ai/sessions/absent.md\n', encoding='utf-8')
        r = self.check(self.orig, code=1)
        self.assertIn('ai/sessions/absent.md', [x['path'] for x in r['git']['missing']])

    def test_environment_delta_snapshot_redaction_and_invalid_input(self):
        self.setup_git()
        folder = self.orig
        (folder / '.env.example').write_text('API_KEY=FAKEVALUE\nOPTION_B=\nexport LOCAL_C=\nEMPTY_D=\n')
        (folder / '.env').write_text('API_KEY=FAKEVALUE\nEMPTY_D=""\n')
        self.env['LOCAL_C'] = 'FAKEVALUE'
        (folder / 'package.json').write_text('{"private":"FAKEVALUE"}')
        self.git(folder, 'remote', 'set-url', 'upstream', 'https://example.invalid/FAKEVALUE')
        # 此测试不加 --remote，不能连接远端。
        file = self.temp / 'doctor.json'
        r = self.check(folder, '--export', file)
        self.assertEqual(['EMPTY_D', 'OPTION_B'], r['environment']['missing_env'])
        self.assertIn('node', r['environment']['tools'])
        self.assertIn('package.json', r['environment']['manifests'])
        data = file.read_text(encoding='utf-8')
        for x in ('OPTION_B', 'API_KEY', 'FAKEVALUE', 'upstream', 'private-mirror', str(self.temp)):
            self.assertNotIn(x, data)
        self.check(folder, '--export', file, code=2)
        self.assertEqual(data, file.read_text(encoding='utf-8'))
        self.check(folder, '--export', folder/'new.json', code=2)
        self.assertFalse((folder/'new.json').exists())
        self.check(folder, '--expect', 'FAKEVALUE', code=2)
        self.check(folder, '--FAKEVALUE', code=2)
        file.write_text('{"schema":1,"token":"FAKEVALUE"}', encoding='utf-8')
        self.check(folder, '--compare', file, code=2)
        (folder / 'package.json').write_text('{}')
        info = json.loads(data)
        info['tools']['python'] = '0.0.0'
        file.write_text(json.dumps(info), encoding='utf-8')
        change = self.check(folder, '--compare', file)['comparison']
        self.assertIn('manifest_hash', change['different_fields'])
        self.assertIn('python', change['different_tools'])

    def test_no_git_no_upstream_and_detached(self):
        self.copy_workspace()
        self.assertEqual('no_repository', self.check(self.orig)['git']['state'])
        self.check(self.orig, '--strict', code=1)
        self.git(self.orig, 'init')
        self.assertEqual('unborn', self.check(self.orig)['git']['state'])
        self.git(self.orig, 'add', '.')
        self.git(self.orig, 'commit', '-m', 'one')
        self.assertEqual('no_upstream', self.check(self.orig, '--remote', code=1)['git']['state'])
        self.git(self.orig, 'checkout', '--detach')
        self.assertIsNone(self.check(self.orig)['git']['branch'])

    def test_missing_required_tools_and_env(self):
        self.setup_git()
        conf = self.orig / 'project.yaml'
        cfg = json.loads(conf.read_text(encoding='utf-8-sig'))
        cfg['technology']['standards'] = ['java', 'react']
        conf.write_text(json.dumps(cfg), encoding='utf-8')
        (self.orig / '.env.example').write_text('REQUIRED_FOR_TEST=FAKEVALUE')
        self.env.pop('REQUIRED_FOR_TEST', None)
        # 不依赖宿主是否安装 Java 或 Node，仅保留 Git 所在目录。
        self.env['PATH'] = str(Path(GIT).parent)
        data = self.check(self.orig, '--strict', code=1)
        self.assertTrue({'python', 'git', 'java', 'javac', 'node'} <= set(data['environment']['tools']))
        self.assertIn('REQUIRED_FOR_TEST', data['environment']['missing_env'])

    def test_no_project_filter_or_hook_execution(self):
        self.setup_git()
        folder = self.orig
        (folder / '.gitattributes').write_text('*.py filter=project\n')
        self.git(folder, 'config', 'filter.project.clean', 'echo FAKEVALUE > forbidden-check')
        (folder / '功能.py').write_text('# modified')
        self.check(folder)
        self.assertFalse((folder / 'forbidden-check').exists())


if __name__ == '__main__':
    unittest.main()
