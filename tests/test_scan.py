"""真实临时工程和本地 Git 历史。无需运行被扫描的业务代码或安装任何依赖。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCAN = ROOT / 'scripts' / 'scan.py'
GIT = shutil.which('git')


class ScanTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory(prefix='scan-local-')
        self.addCleanup(holder.cleanup)
        self.sandbox = Path(holder.name).resolve()
        self.p = self.sandbox / '演示 project'
        self.p.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        self.env.update(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', HOME=str(self.sandbox),
                        GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL='file')

    def put(self, rel, body=''):
        f = self.p / rel
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_text(body, encoding='utf-8')
        return f

    def scan(self, *args, code=0, folder=None):
        p = subprocess.run([sys.executable, '-B', str(SCAN), '--json', '--root', str(folder or self.p),
                            *map(str, args)], cwd=self.sandbox, env=self.env, capture_output=True,
                           encoding='utf-8', timeout=20)
        self.assertEqual(code, p.returncode, p.stdout + p.stderr)
        for forbidden in ('FAKEVALUE', str(self.sandbox), 'https://', 'Traceback'):
            self.assertNotIn(forbidden, p.stdout + p.stderr)
        return json.loads(p.stdout)

    def test_unmanaged_and_empty(self):
        r = self.scan()
        self.assertEqual(0, r['stats']['modules'])
        self.assertIsNone(r['git']['commits'])
        self.assertEqual('none', r['collaboration']['mode'])
        self.assertIn('AGENTS.md', r['collaboration']['missing'])
        self.assertIn('--mode new', r['suggestions'][0])
        self.assertFalse(list(self.p.iterdir()))
        self.put('AGENTS.md', '保留 FAKEVALUE')
        self.put('README.md', 'FAKEVALUE')
        r = self.scan()
        self.assertIn('--mode sidecar', r['suggestions'][0])
        self.assertEqual(['AGENTS.md'], r['collaboration']['present'])

    def test_multimodule_spring_vue_sql_and_compose(self):
        self.put('backend/pom.xml', '''<project><artifactId>spring-boot-starter-web</artifactId>
        <artifactId>mybatis-plus-boot-starter</artifactId><artifactId>mysql-connector-j</artifactId>
        <password>FAKEVALUE</password></project>''')
        self.put('backend/src/main/java/shop/Application.java', '@SpringBootApplication class Application {}')
        self.put('backend/src/main/java/shop/OrderController.java', '''@RestController
        @RequestMapping("/api") public class OrderController {
            @GetMapping("/orders/{id}") public String get() { return "FAKEVALUE"; }
            @PostMapping(path = "/orders") public String add() { return ""; }
        }''')
        self.put('backend/src/main/resources/application.yaml', 'password: FAKEVALUE\nurl: jdbc:mysql://private')
        self.put('backend/src/test/java/shop/OrderTest.java')
        self.put('backend/db/schema.sql', '''-- CREATE TABLE not_counted (id INT);
            CREATE TABLE orders (id BIGINT); CREATE TABLE IF NOT EXISTS FAKEVALUE(id INT);''')
        self.put('web/package.json', json.dumps({'dependencies': {'vue': '^3.5.0', 'vue-router': '4'},
                  'devDependencies': {'vite': '*'}, 'scripts': {'dev': 'echo FAKEVALUE', 'test': 'FAKEVALUE'}}))
        self.put('web/pnpm-lock.yaml', 'url: https://FAKEVALUE')
        self.put('web/src/main.ts', "import {createApp} from 'vue'")
        self.put('web/src/views/Orders.vue')
        self.put('web/src/router/index.ts', "const routes = [{ path: '/orders', component: Orders }]")
        self.put('web/src/__tests__/orders.spec.ts')
        self.put('docker-compose.yml', 'services:\n  cache:\n    image: redis:7\n    password: FAKEVALUE')
        d = self.scan()
        self.assertTrue({'java', 'spring-boot', 'mybatis-plus', 'vue3', 'mysql', 'redis', 'docker'} <= set(d['stacks']))
        self.assertTrue({'Vite', 'Vue 3', 'Vue Router', 'Spring Boot', 'MyBatis-Plus'} <= set(d['frameworks']))
        self.assertTrue({'Maven', 'pnpm'} <= set(d['managers']))
        self.assertTrue({'mvn test', 'pnpm run dev', 'mvn spring-boot:run', 'docker compose up'} <= set(d['commands']))
        self.assertIn('GET /api/orders/{id}', d['apis'][0])
        self.assertIn('POST /api/orders', d['apis'][1])
        self.assertIn('/orders', d['routes'][0])
        self.assertEqual([3, 2, 2, 1, 2, 1, 1], [d['stats'][x] for x in
                         ('modules', 'apis', 'tables', 'pages', 'tests', 'controllers', 'routers')])
        self.assertTrue(any('COMMENT' in risk for risk in d['risks']))

    def test_gradle_android_python_and_react(self):
        self.put('mobile/settings.gradle.kts', 'include(":app")')
        self.put('mobile/app/build.gradle.kts', 'plugins { id("com.android.application"); kotlin("android") }')
        self.put('mobile/app/src/main/AndroidManifest.xml', '<action android:name="android.intent.action.MAIN"/>')
        self.put('mobile/app/src/main/java/demo/MainActivity.kt', 'class MainActivity')
        self.put('mobile/app/src/androidTest/java/demo/SmokeTest.kt')
        self.put('api/requirements.txt', 'fastapi==1\npytest\npsycopg2')
        self.put('api/pyproject.toml', '[tool.poetry]\nname = "FAKEVALUE"')
        self.put('api/main.py', '''from fastapi import FastAPI
app = FastAPI()
@app.get("/health")
def health():
    pass
raise RuntimeError("FAKEVALUE")
''')
        self.put('admin/package.json', '{"dependencies":{"react":"18"},"scripts":{"start":"FAKEVALUE"}}')
        self.put('admin/package-lock.json')
        self.put('admin/App.tsx', 'const page = <Route path="/admin" element={home}/>;')
        d = self.scan()
        self.assertTrue({'Kotlin', 'Python', 'TypeScript'} <= set(d['languages']))
        self.assertTrue({'android', 'python', 'react'} <= set(d['stacks']))
        self.assertIn('PostgreSQL', d['databases'])
        self.assertIn('python -m uvicorn main:app', d['commands'])
        self.assertIn('python -m pytest', d['commands'])
        self.assertIn('gradle assembleDebug', d['commands'])
        self.assertIn('npm run start', d['commands'])
        self.assertEqual('GET /health · api/main.py', d['apis'][0])
        self.assertIn('/admin', d['routes'][0])

    def test_installed_template_is_not_a_python_or_frontend_project(self):
        for name in ('aikit.py', 'project.yaml', 'ai/TASK_BOARD.md', 'scripts/kit.py',
                     'scripts/dashboard.html', 'scripts/product_panel.html', 'scripts/prompt_center.html',
                     'tests/browser_product.js', 'tests/test_product.py', 'tests/test_prompt_center.py', 'tests/test_release.py', 'maintainers/release.py'):
            self.put(name)
        m = self.scan()
        self.assertFalse(m['modules'])
        self.assertFalse(m['languages'])
        self.assertFalse(m['stacks'])
        self.put('backend/pom.xml', '<artifactId>spring-boot</artifactId>')
        self.assertIn('spring-boot', self.scan()['stacks'])

    def test_sidecar_partial_and_trace(self):
        self.put('main.py', "if __name__ == '__main__': pass")
        self.put('.ai-kit/ai/TASK_BOARD.md', 'FAKEVALUE')
        self.put('.ai-kit/ai/HANDOFF.md', 'FAKEVALUE')
        self.put('.ai-kit/scripts/dummy.py', 'import django')
        self.put('.ai-kit/docs/00-project/TRACEABILITY.md', '''<!-- DATA -->
| 需求 | 功能 | 任务 | 原型 | 接口 | 数据 | 验收 | 实现 | 说明 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R-001 | F-001 | T-001 | - | - | - | - | absent.py | FAKEVALUE |
<!-- END -->''')
        d = self.scan()
        self.assertEqual('sidecar', d['collaboration']['mode'])
        self.assertNotIn('Django', d['frameworks'])
        self.assertEqual(1, d['stats']['trace_rows'])
        self.assertTrue(any('实现文件' in x for x in d['risks']))
        self.assertEqual(d, self.scan(folder=self.p / '.ai-kit'))
        self.put('ai/TASK_BOARD.md')
        self.assertEqual('ambiguous', self.scan()['collaboration']['mode'])

    def test_static_only_exclusions_and_no_raw_scripts(self):
        self.put('package.json', json.dumps({'scripts': {'dev': 'node FAKEVALUE', 'leak': 'FAKEVALUE'}}))
        self.put('vite.config.ts', 'throw new Error("FAKEVALUE")')
        self.put('main.py', 'from pathlib import Path\nPath("DANGER").touch()\n')
        self.put('node_modules/src/router.ts', "const page = {path: '/FAKEVALUE'}")
        self.put('secrets/main.py', 'import django')
        self.put('.env', 'API_TOKEN=FAKEVALUE')
        self.put('secret-FAKEVALUE.py')
        self.put('src/routes.ts', '''const routes = [{path: '/secret/FAKEVALUE'}, {path: 'https://FAKEVALUE'}]''')
        self.put('large.py', 'import flask\\n' * 50000)
        self.put('submodule/.git')
        self.put('submodule/main.py', 'import django')
        d = self.scan()
        self.assertFalse(d['routes'])
        self.assertTrue(d['stats']['limited'])
        self.assertEqual(1, d['stats']['nested'])
        self.assertNotIn('Flask', d['frameworks'])
        self.assertNotIn('Django', d['frameworks'])
        self.assertEqual(['npm run dev'], d['commands'])
        self.assertFalse((self.p / 'DANGER').exists())
        self.assertFalse((self.sandbox / 'DANGER').exists())
        self.assertTrue(any('测试文件' in x for x in d['risks']))

    def test_output_exclusive_and_sanitized(self):
        self.put('src/application.properties', 'spring.datasource.password=FAKEVALUE')
        (self.p / 'docs').mkdir()
        self.scan('--output', 'docs/项目扫描.md')
        output = self.p / 'docs/项目扫描.md'
        body = output.read_text(encoding='utf-8')
        self.assertIn('智能项目扫描', body)
        self.assertNotIn('FAKEVALUE', body)
        for bad in ('docs/项目扫描.md', 'new/f.md', 'README.txt', '.git/f.md', '../escape.md',
                    'AGENTS.md', str(self.sandbox / 'outside.md')):
            self.scan('--output', bad, code=2)
        self.assertEqual(body, output.read_text(encoding='utf-8'))
        self.assertFalse((self.sandbox / 'escape.md').exists())
        self.scan('--FAKEVALUE', code=2)
        self.scan(folder=self.sandbox / 'FAKEVALUE', code=2)

    def test_links_never_followed(self):
        outer = self.sandbox / 'outer'
        outer.mkdir()
        (outer / 'main.py').write_text('import django')
        try:
            (self.p / 'alias').symlink_to(outer, target_is_directory=True)
            (self.p / 'main.py').symlink_to(outer / 'main.py')
        except OSError:
            self.skipTest('系统未开放符号链接')
        d = self.scan()
        self.assertFalse(d['frameworks'])
        self.assertGreaterEqual(d['stats']['links'], 2)
        self.scan('--output', 'alias/leak.md', code=2)
        self.assertFalse((outer / 'leak.md').exists())

    @unittest.skipUnless(GIT, '需要 Git')
    def test_git_summary_without_logs_or_authors(self):
        def git(*args):
            subprocess.run([GIT, *args], cwd=self.p, env=self.env, capture_output=True, check=True)
        git('init')
        git('remote', 'add', 'origin', 'https://example.invalid/FAKEVALUE')
        for _ in range(2):
            git('-c', 'user.name=FAKEVALUE', '-c', 'user.email=fake@example.invalid',
                'commit', '--allow-empty', '-m', 'FAKEVALUE')
        d = self.scan()
        self.assertEqual({'state': 'local', 'commits': 2, 'shallow': False}, d['git'])


if __name__ == '__main__':
    unittest.main()
