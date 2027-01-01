"""本地静态扫描。可直接查看未接入的工程，不运行项目命令，不安装依赖。"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True
import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

if __package__:
    from .kit import BOARD, COLUMNS, FOCUS, HANDOFF, REGISTER, ROOT, STACKS, TRACE, dump, linklike, safe, split, table
else:
    from kit import BOARD, COLUMNS, FOCUS, HANDOFF, REGISTER, ROOT, STACKS, TRACE, dump, linklike, safe, split, table

# 绝不回显任意配置、脚本、SQL 语句、日志、仓库 URL 或错误原文。
LIMIT_FILES, LIMIT_BYTES, PER_FILE = 30000, 32 * 1024 * 1024, 512 * 1024
LIMIT_MODULES, LIMIT_ITEMS = 80, 100
SKIP = set(('node_modules vendor target dist build out bin obj coverage __pycache__ '
            'venv virtualenv site-packages env cache caches generated private secrets secret '
            'credentials keys certs certificates backups backup logs uploads storage dump dumps '
            'data datasets fixtures tmp temp pods deriveddata bower_components').split())
SENSITIVE = re.compile(
    r'(?i)(?:password|passwd|credential|secret|access[-_.]?key|api[-_.]?key|private[-_.]?key|'
    r'(?:^|[./_-])(?:token|auth[-_.]?token|key|keystore|id_rsa|oauth|sessionid|vault|'
    r'gh[pousr]|github_pat|glpat|sk|xox[baprs])(?:$|[./_-])|[a-z\d]{30,}|\d{10,})')
MARKERS = set(('pom.xml build.gradle build.gradle.kts settings.gradle settings.gradle.kts '
               'package.json requirements.txt pyproject.toml pipfile setup.py setup.cfg go.mod cargo.toml').split())
LOCKS = {'package-lock.json': 'npm', 'npm-shrinkwrap.json': 'npm', 'yarn.lock': 'Yarn',
         'pnpm-lock.yaml': 'pnpm', 'bun.lock': 'Bun', 'bun.lockb': 'Bun',
         'poetry.lock': 'Poetry', 'uv.lock': 'uv', 'pipfile.lock': 'Pipenv', 'pdm.lock': 'PDM'}
COMPOSE = {'docker-compose.yml', 'docker-compose.yaml', 'compose.yml', 'compose.yaml'}
MISC = {'dockerfile', 'androidmanifest.xml', 'schema.prisma', 'pytest.ini', 'tox.ini',
        'libs.versions.toml', 'mvnw', 'mvnw.cmd', 'gradlew', 'gradlew.bat', 'pnpm-workspace.yaml'}
CONFIG = re.compile(r'(?:application|bootstrap)(?:[-.][\w-]+)?\.(?:ya?ml|properties)|'
                    r'(?:vite|vue|next|nuxt|vitest|jest|playwright|webpack)\.config\.[cm]?[jt]s|'
                    r'(?:tsconfig|jsconfig)\.json|requirements[-.][\w.-]+\.txt|settings\.py')
LANG = {'.java': 'Java', '.kt': 'Kotlin', '.py': 'Python', '.go': 'Go', '.rs': 'Rust',
        '.ts': 'TypeScript', '.tsx': 'TypeScript', '.jsx': 'JavaScript', '.js': 'JavaScript',
        '.mjs': 'JavaScript', '.cjs': 'JavaScript', '.vue': 'Vue', '.sql': 'SQL', '.html': 'HTML'}
WEB = {'.js', '.jsx', '.ts', '.tsx', '.vue', '.mjs', '.cjs'}
COLLAB = ('AGENTS.md', 'CLAUDE.md', 'aikit.py', 'project.yaml', BOARD, FOCUS, HANDOFF, TRACE, REGISTER,
          'ai/PROJECT_CONTEXT.md', 'ai/DEVELOPMENT_PLAN.md', 'ai/DECISIONS.md')
FIELDS = 'roles languages stacks frameworks dependencies managers databases configs entries tests pages routes apis tables controllers routers commands'.split()
LABELS = ('项目角色', '语言和文件类型', '技术规范候选', '框架与工具', '已识别依赖', '依赖管理', '数据库与缓存',
          '配置与清单', '启动入口候选', '测试文件', '页面候选', '前端路由', '后端接口', '建表线索',
          '控制器文件', '路由文件', '待确认的命令')
FRAMEWORKS = {
    'spring-boot': 'Spring Boot', 'mybatis-plus': 'MyBatis-Plus', 'junit': 'JUnit',
    'androidx.compose': 'Jetpack Compose', 'fastapi': 'FastAPI', 'django': 'Django',
    'flask': 'Flask', 'pytest': 'pytest', 'sqlalchemy': 'SQLAlchemy', 'uvicorn': 'Uvicorn',
    'vue-router': 'Vue Router', 'react': 'React', 'react-router-dom': 'React Router',
    'vite': 'Vite', 'vitest': 'Vitest', 'jest': 'Jest', 'express': 'Express',
    '@nestjs/core': 'NestJS', 'next': 'Next.js', 'nuxt': 'Nuxt', 'pinia': 'Pinia',
    'playwright': 'Playwright', '@playwright/test': 'Playwright', 'prisma': 'Prisma'}
DB = {'MySQL': r'mysql|pymysql', 'PostgreSQL': r'postgres(?:ql)?|psycopg\d?|pg',
      'SQLite': r'sqlite3?', 'Redis': r'redis', 'MongoDB': r'mongodb|mongoose|pymongo',
      'MariaDB': r'mariadb', 'H2': r'com\.h2database|jdbc:h2'}
JS_MANAGERS = {'npm', 'pnpm', 'Yarn', 'Bun'}


def public(value):
    """允许有限的普通相对名称，控制符、签名、标记和异常长串均丢弃。"""
    return (len(value) <= 180 and not SENSITIVE.search(value)
            and re.fullmatch(r'[\w./ -]+', value) and '..' not in value
            and not value.startswith(('-', '/', ' ')))


def roots(location):
    p = Path(location)
    if any(linklike(item) for item in (p, *p.parents)):
        raise ValueError()
    p = p.resolve(strict=True)
    if not p.is_dir() or p == p.parent:
        raise ValueError()
    business = p.parent if p.name == '.ai-kit' else p
    if business == business.parent:
        raise ValueError()
    return business


def regular(file):
    return not linklike(file) and file.is_file() and file.stat().st_nlink == 1


def exists(root, name):
    try:
        return regular(safe(root, name))
    except (OSError, ValueError):
        return False


def collaboration(root):
    side = root / '.ai-kit'
    def inspect(folder):
        if linklike(folder) or not folder.is_dir():
            return []
        return [f for f in COLLAB if exists(folder, f)]

    def active(files):
        return BOARD in files or ('project.yaml' in files and
                                   any(f in files for f in ('aikit.py', FOCUS, HANDOFF)))

    a, b = inspect(root), inspect(side)
    mode = ('ambiguous' if active(a) and active(b) else 'root' if active(a)
            else 'sidecar' if active(b) else 'none')
    chosen = b if mode == 'sidecar' else a
    return {'mode': mode, 'present': chosen, 'missing': [n for n in COLLAB if n not in chosen],
            'root_files': a, 'sidecar_files': b}


def git_summary(root):
    """仅计数，不启动任何仓库内程序，不查询远程，不读取作者及提交说明。"""
    result = {'commits': None, 'shallow': None, 'state': 'unknown'}
    directory = root / '.git'
    if linklike(directory):
        return result
    if not directory.exists():
        result['state'] = 'absent'
        return result
    if not directory.is_dir() or not regular(directory / 'HEAD'):
        return result
    # 不使用外部配置包含、对象替代目录或链接到其他位置的工作树。
    try:
        for path in ('config', 'config.worktree', 'refs', 'objects', 'objects/info', 'shallow'):
            if linklike(directory / path):
                return result
        for path in ('commondir', 'objects/info/alternates', 'objects/info/http-alternates'):
            if linklike(directory / path) or (directory / path).exists():
                return result
        for path in ('config', 'config.worktree'):
            cfg = directory / path
            if cfg.exists():
                if not regular(cfg) or cfg.stat().st_size > 65536:
                    return result
                if re.search(rb'(?im)^\s*\[\s*include', cfg.read_bytes()):
                    return result
    except OSError:
        return result
    binary = shutil.which('git')
    if not binary:
        return result
    path = Path(binary).absolute()
    if path.is_relative_to(root) or path.resolve().is_relative_to(root) or (
            os.name == 'nt' and path.suffix.lower() != '.exe'):
        return result
    env = {k: v for k, v in os.environ.items() if k.upper() in
           {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TMP', 'TEMP'}}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH='1',
               GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='', GIT_TERMINAL_PROMPT='0', LC_ALL='C')
    try:
        p = subprocess.run([str(path), '--no-replace-objects', '-c', 'core.hooksPath=' + os.devnull,
                            '-c', 'core.fsmonitor=false', '--git-dir=' + str(directory),
                            'rev-list', '--count', 'HEAD'], cwd=path.parent, env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, shell=False, timeout=5)
        if p.returncode == 0 and re.fullmatch(rb'\d{1,12}', p.stdout.strip()):
            result.update(state='local', commits=int(p.stdout), shallow=(directory / 'shallow').exists())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return result


def source_files(root, info, stats):
    """确定性、有限遍历。只为可识别文件建立路径索引。"""
    own = 'aikit.py' in info['root_files'] and exists(root, 'scripts/kit.py')
    todo = [(root, 0)]
    candidates = []
    while todo:
        folder, depth = todo.pop()
        try:
            if folder != root and (linklike(folder / '.git') or (folder / '.git').exists()):
                stats['nested'] += 1
                continue
            rows = []
            with os.scandir(folder) as listing:
                for row in listing:
                    if stats['visited'] >= LIMIT_FILES:
                        stats['limited'] = True
                        todo.clear()
                        break
                    stats['visited'] += 1
                    rows.append(row.name)
            children = []
            for name in sorted(rows):
                path, file = folder / name, name.lower()
                rel = path.relative_to(root).as_posix()
                if linklike(path):
                    stats['links'] += 1
                    continue
                if (file.startswith('.') or not public(rel) or file in SKIP or
                        (own and (rel in {'aikit.py', 'ai', 'prompts', 'templates', 'rules', 'examples',
                                          'maintainers/release.py', 'maintainers/sync_readmes.py',
                                          'tests/browser_dashboard.py', 'demo/create.py', 'demo/test_demo.py',
                                          'scripts/dashboard.html', 'scripts/prompt_center.html',
                                          'scripts/product_panel.html', 'tests/browser_product.js'} or
                                  (folder == root / 'scripts' and file.endswith('.py')) or
                                  (folder == root / 'tests' and file.startswith('test_') and
                                   file[5:-3] in {'cli', 'doctor', 'quality', 'upgrade', 'workflow', 'scan',
                                                  'dashboard', 'context', 'automation', 'history', 'impact', 'team',
                                                  'knowledge', 'preferences', 'trace', 'memory', 'p1', 'release',
                                                  'product', 'prompt_center'})))):
                    stats['excluded'] += 1
                    continue
                if path.is_dir():
                    if depth < 16:
                        children.append((path, depth + 1))
                    else:
                        stats['limited'] = True
                    continue
                if not regular(path):
                    stats['links'] += 1
                    continue
                if (file in MARKERS or file in MISC or file in COMPOSE or file in LOCKS
                        or CONFIG.fullmatch(file) or path.suffix.lower() in LANG):
                    candidates.append(path)
            todo.extend(reversed(children))
        except OSError:
            stats['unreadable'] += 1
    return sorted(candidates)


def contents(path, stats):
    try:
        if not regular(path) or path.stat().st_size > min(PER_FILE, LIMIT_BYTES - stats['bytes']):
            stats['limited'] = True
            return ''
        with path.open('rb') as f:
            data = f.read(PER_FILE + 1)
        stats['bytes'] += len(data)
        if len(data) > PER_FILE or b'\0' in data:
            stats['unreadable'] += 1
            return ''
        return data.decode('utf-8-sig')
    except (OSError, UnicodeError):
        stats['unreadable'] += 1
        return ''


def module_for(file, root, markers):
    for parent in file.parents:
        if parent in markers:
            return parent
        if parent == root:
            break
    parts = file.relative_to(root).parts
    if len(parts) > 1 and parts[0].lower() in {
            'frontend', 'backend', 'api', 'web', 'server', 'app', 'client', 'ui', 'mobile', 'android'}:
        return root / parts[0]
    return root


def literal(value):
    """仅保留简单的声明路径，不接受完整 URL、查询串、字符串拼接、密钥和长标识。"""
    if (len(value) > 120 or SENSITIVE.search(value) or '..' in value or '//' in value
            or not re.fullmatch(r'/[\w:/{}.*-]*', value)
            or re.search(r'[A-Z]{8,}', value)
            or any(len(x) > 32 for x in value.split('/'))):
        return ''
    return value


def endpoints(text, ext, m, rel, stats):
    def api(method, path, prefix=''):
        full = literal('/' + '/'.join(x.strip('/') for x in (prefix, path) if x.strip('/')))
        if full and '://' not in path and '://' not in prefix:
            m['apis'].add(method.upper() + ' ' + full + ' · ' + rel)
            m['roles'].add('后端')
        else:
            stats['redacted'] += 1

    if ext in {'.java', '.kt'}:
        # 类上的公共前缀仅处理单一字面量，不推导常量、继承或网关前缀。
        prefix = ''
        klass = re.search(r'\b(?:class|interface)\s+\w+', text)
        for x in re.finditer(r'@(Request|Get|Post|Put|Delete|Patch)Mapping\b(?:\s*\(([^)]{0,360})\))?', text):
            kind, args = x.group(1), x.group(2) or ''
            match = re.search(r'(?:^|(?:value|path)\s*=)\s*"([^"]{0,160})"', args)
            if args.strip() and not match and not re.search(r'method\s*=', args):
                stats['redacted'] += 1
                continue
            route = match.group(1) if match else ''
            if klass and x.start() < klass.start() and kind == 'Request':
                prefix = route
                continue
            method = re.search(r'RequestMethod\.(GET|POST|PUT|PATCH|DELETE)\b', args)
            api(method.group(1) if method else 'ANY' if kind == 'Request' else kind, route, prefix)
    if ext in WEB | {'.py'}:
        if ext == '.py':
            pattern = r'@\w+\.(get|post|put|delete|patch|route|api_route)\(\s*["\x27]([^"\x27\n]{0,160})["\x27]'
        else:
            pattern = r'\b(?:app|server|router|fastify)\.(get|post|put|delete|patch|all)\(\s*["\x27]([^"\x27\n]{0,160})["\x27]'
        for method, route in re.findall(pattern, text, re.I):
            api('ANY' if method.lower() in ('api_route', 'route', 'all') else method, route)
        if ext == '.py' and rel.endswith('urls.py'):
            for route in re.findall(r'\bpath\(\s*["\x27]([^"\x27\n]{0,160})["\x27]', text):
                api('ANY', route)
        if ext in WEB:
            for route in re.findall(r'(?:\bpath\s*:|<Route\b[^>\n]{0,120}\bpath\s*=)\s*["\x27]([^"\x27\n]{1,160})["\x27]', text):
                if literal(route):
                    m['routes'].add(route + ' · ' + rel)
                    m['roles'].add('前端')
                else:
                    stats['redacted'] += 1


def identify(m, text):
    for name, pattern in DB.items():
        if re.search(r'(?<!\w)(?:' + pattern + r')(?!\w)', text, re.I):
            m['databases'].add(name)
    for key, display in FRAMEWORKS.items():
        if re.search(r'(?<!\w)' + re.escape(key) + r'(?!\w)', text, re.I):
            m['frameworks'].add(display)
            m['dependencies'].add(key)


def analyze(file, root, base, m, stats):
    name, suffix = file.name.lower(), file.suffix.lower()
    rel = file.relative_to(root).as_posix()
    local = file.relative_to(base).as_posix().lower()
    checklist = m['_signals']
    if name in LOCKS:
        m['configs'].add(rel)
        m['managers'].add(LOCKS[name])
        return
    if name in MARKERS or name in COMPOSE or name in MISC or CONFIG.fullmatch(name):
        m['configs'].add(rel)
    if name.startswith(('gradlew', 'mvnw')):
        return
    if suffix in LANG:
        m['languages'].add(LANG[suffix])
    is_test = (bool({'test', 'tests', 'androidtest', '__tests__', 'spec', 'e2e'} & set(local.split('/')[:-1]))
               or bool(re.search(r'(?:test_.*|.*_test)\.py$|(?:\.test|\.spec)\.[jt]sx?$|'
                                 r'tests?\.(?:kt|java)$|_test\.go$', name)))
    if is_test and suffix in LANG:
        m['tests'].add(rel)
        if suffix == '.py':
            checklist.add('python-tests')
        return
    if suffix in WEB | {'.html'}:
        if ('/pages/' in '/' + local or '/views/' in '/' + local or
                name in ('page.jsx', 'page.tsx', 'page.js', 'index.html')):
            m['pages'].add(rel)
            m['roles'].add('前端')
        if name in ('index.html', 'main.js', 'main.ts', 'main.tsx', 'main.jsx', 'app.vue', 'app.tsx', 'app.jsx'):
            m['entries'].add(rel)
        if name.startswith('vite.config.'):
            m['frameworks'].add('Vite')
        if suffix == '.html':
            return
    if name == 'dockerfile' or name in COMPOSE:
        m['stacks'].add('docker')
        checklist.add('compose' if name in COMPOSE else 'docker')
        if name in COMPOSE:
            identify(m, contents(file, stats))
        return
    if name == 'package.json':
        checklist.add('package')
        try:
            obj = json.loads(contents(file, stats))
            if not isinstance(obj, dict):
                raise ValueError()
            for field in ('dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies'):
                deps = obj.get(field, {})
                if isinstance(deps, dict):
                    identify(m, '\n'.join(str(d) for d in deps))
                    if 'vue' in deps:
                        m['dependencies'].add('vue')
                        v = str(deps['vue'])
                        major = re.match(r'^\s*(?:[~^=]|>=)?\s*v?([23])(?:[.\s]|$)', v)
                        m['frameworks'].add('Vue ' + major[1] if major else 'Vue（版本待核实）')
            scripts = obj.get('scripts', {})
            if isinstance(scripts, dict):
                for action in ('start', 'dev', 'serve', 'test', 'test:unit', 'test:e2e'):
                    if isinstance(scripts.get(action), str):
                        checklist.add('npm:' + action)
            pkg = str(obj.get('packageManager', '')).split('@')[0].lower()
            for manager in JS_MANAGERS:
                if manager.lower() == pkg:
                    m['managers'].add(manager)
        except (ValueError, RecursionError):
            stats['unreadable'] += 1
        m['frameworks'].add('Node.js')
        return
    if name in ('pom.xml', 'build.gradle', 'build.gradle.kts', 'settings.gradle',
                'settings.gradle.kts', 'libs.versions.toml', 'androidmanifest.xml'):
        text = contents(file, stats)
        identify(m, text)
        if name == 'pom.xml':
            m['languages'].add('Java')
            m['managers'].add('Maven')
            m['stacks'].add('java')
        elif name != 'androidmanifest.xml':
            m['managers'].add('Gradle')
        if re.search(r'kotlin|org\.jetbrains\.kotlin', text, re.I):
            m['languages'].add('Kotlin')
        if re.search(r'\bjava(?:-library)?\b', text):
            m['languages'].add('Java')
        if name == 'androidmanifest.xml' or re.search(r'(?:com\.android\.|android\s*\{|androidx\.)', text):
            m['stacks'].add('android')
            if 'android.intent.action.MAIN' in text:
                m['entries'].add(rel)
        if name in ('pom.xml', 'build.gradle', 'build.gradle.kts'):
            checklist.add('jvm-build')
        return
    if name.startswith('requirements') or name in ('pyproject.toml', 'pipfile', 'setup.cfg', 'setup.py',
                                                  'tox.ini', 'pytest.ini'):
        m['stacks'].add('python')
        m['languages'].add('Python')
        text = contents(file, stats)
        identify(m, text)
        if name.startswith('requirements') or name in ('setup.cfg', 'setup.py'):
            m['managers'].add('pip')
        elif name == 'pyproject.toml':
            m['managers'].add('pyproject.toml')
            if '[tool.poetry' in text:
                m['managers'].add('Poetry')
        elif name == 'pipfile':
            m['managers'].add('Pipenv')
        if name == 'pytest.ini':
            m['frameworks'].add('pytest')
        return
    if name in ('go.mod', 'cargo.toml'):
        m['managers'].add('Go Modules' if name == 'go.mod' else 'Cargo')
        return
    if suffix == '.sql':
        text = contents(file, stats)
        identify(m, text)
        if re.search(r'\b(?:AUTO_INCREMENT|ENGINE\s*=\s*InnoDB)\b', text, re.I):
            m['databases'].add('MySQL')
        sql = re.sub(r'--[^\n]*|/\*.*?\*/', '', text, flags=re.S)
        n = len(re.findall(r'\bcreate\s+(?:(?:temporary|temp)\s+)?table\b', sql, flags=re.I))
        if n:
            m['tables'].add(rel + ' · ' + str(n) + ' 处')
            stats['tables'] += n
            if not re.search(r'\bcomment\b', sql, re.I):
                stats['sql_without_comments'] += 1
        return
    if name == 'schema.prisma' or CONFIG.fullmatch(name) and suffix != '.py':
        identify(m, contents(file, stats))
        return
    if suffix not in WEB | {'.java', '.kt', '.py'}:
        return
    text = contents(file, stats)
    if suffix == '.py':
        text = re.sub(r'(?m)^[ \t]*#[^\n]*', '', text)
    else:
        text = re.sub(r'(?m)^[ \t]*//[^\n]*|/\*[\s\S]*?\*/', '', text)
    # 只匹配固定技术标记，不输出 import、注释、配置值或文件正文。
    if suffix in {'.java', '.kt'}:
        if '@SpringBootApplication' in text or 'org.springframework.boot' in text:
            m['frameworks'].add('Spring Boot')
        if 'com.baomidou.mybatisplus' in text:
            m['frameworks'].add('MyBatis-Plus')
        if ('@SpringBootApplication' in text or 'static void main(' in text or
                'fun main(' in text or name in ('mainactivity.kt', 'mainactivity.java')):
            m['entries'].add(rel)
        if name.endswith(('controller.java', 'controller.kt')) or re.search(r'@(?:Rest)?Controller\b', text):
            m['roles'].add('后端')
            m['controllers'].add(rel)
    if suffix == '.py':
        imports = '\n'.join(re.findall(r'^\s*(?:import|from)\s+([\w.]+)', text, re.M))
        identify(m, imports)
        if re.search(r'__name__\s*==\s*["\x27]__main__["\x27]', text) or name in ('manage.py', '__main__.py', 'asgi.py', 'wsgi.py'):
            m['entries'].add(rel)
            if local in ('manage.py', 'main.py', 'app.py'):
                checklist.add('entry:' + local)
        if re.search(r'(?m)^\s*app\s*=\s*(?:FastAPI|Flask)\(', text):
            m['entries'].add(rel)
            if local in ('main.py', 'app.py') and 'FastAPI(' in text:
                checklist.add('api:' + local[:-3])
    if suffix in WEB:
        if 'createApp(' in text and re.search(r'from\s*["\x27]vue["\x27]', text):
            m['frameworks'].add('Vue 3')
        if re.search(r'from\s*["\x27](?:react|react-dom(?:/client)?)["\x27]', text):
            m['frameworks'].add('React')
        if name in ('server.js', 'server.ts') and 'listen(' in text:
            m['entries'].add(rel)
    if (re.search(r'(?:^|/)(?:routers?|routes?)(?:[./_]|$)', local) or name == 'urls.py'
            or 'createRouter(' in text or 'APIRouter(' in text):
        m['routers'].add(rel)
    endpoints(text, suffix, m, rel, stats)


def finalize(m, parent_managers, risks, unknown):
    sig, fw, roles, stacks = m.pop('_signals'), m['frameworks'], m['roles'], m['stacks']
    for display, code in (('Vue 3', 'vue3'), ('React', 'react'), ('Spring Boot', 'spring-boot'),
                          ('MyBatis-Plus', 'mybatis-plus')):
        if display in fw:
            stacks.add(code)
    if 'Java' in m['languages'] or {'spring-boot', 'mybatis-plus'} & stacks:
        stacks.add('java')
    if 'Python' in m['languages']:
        stacks.add('python')
    stacks.update(x.lower() for x in m['databases'] if x.lower() in STACKS)
    if fw & {'Vue 2', 'Vue 3', 'Vue（版本待核实）', 'React', 'Next.js', 'Nuxt', 'Vue Router'} or 'Vue' in m['languages']:
        roles.add('前端')
    if fw & {'Spring Boot', 'MyBatis-Plus', 'Django', 'FastAPI', 'Flask', 'Express', 'NestJS'}:
        roles.add('后端')
    if 'android' in stacks:
        roles.add('Android')
    if not roles and m['tables']:
        roles.add('数据库脚本')
    if not roles and (m['languages'] or 'package' in sig):
        roles.add('程序或库（用途待核实）')
    if not roles:
        roles.add('构建或配置')
    cmds = m['commands']
    if 'package' in sig:
        managers = m['managers'] & JS_MANAGERS or parent_managers
        if not managers:
            risks.add('存在缺少可辨认包管理器或锁文件的前端或 Node.js 模块，暂以 npm 列出命令候选。')
            managers = {'npm'}
        m['managers'].update(managers)
        if len(managers) > 1:
            risks.add('同一模块出现多种 Node.js 包管理器，先核实锁文件与工作区约定。')
        else:
            manager = next(iter(managers)).lower()
            for action in sig:
                if action.startswith('npm:'):
                    cmds.add(manager + ' run ' + action[4:])
    if 'jvm-build' in sig:
        if 'Maven' in m['managers']:
            cmds.add('mvn test')
            if 'Spring Boot' in fw:
                cmds.add('mvn spring-boot:run')
        if 'Gradle' in m['managers']:
            cmds.add('gradle test')
            if 'Spring Boot' in fw:
                cmds.add('gradle bootRun')
            if 'android' in stacks:
                cmds.add('gradle assembleDebug')
    if 'pytest' in fw:
        cmds.add('python -m pytest')
    elif 'python-tests' in sig:
        cmds.add('python -m unittest discover')
    if 'entry:manage.py' in sig and 'Django' in fw:
        cmds.update(('python manage.py runserver', 'python manage.py test'))
    for name in ('main', 'app'):
        if 'api:' + name in sig:
            cmds.add('python -m uvicorn ' + name + ':app')
        elif 'entry:' + name + '.py' in sig:
            cmds.add('python ' + name + '.py')
    if 'compose' in sig:
        cmds.add('docker compose up')
    if 'Go Modules' in m['managers']:
        cmds.add('go test ./...')
    if 'Cargo' in m['managers']:
        cmds.add('cargo test')
    if m['controllers'] and not m['apis']:
        unknown.add('有控制器但未识别出静态接口，请检查注解常量、继承或代码生成。')
    if m['routers'] and not m['routes'] and not m['apis']:
        unknown.add('有路由文件但未识别到静态路径，请检查动态注册及嵌套路由。')


def review(root, info, modules, stats, history):
    risks, unknown, advice = set(), set(), []
    mode = info['mode']
    selected = root / '.ai-kit' if mode == 'sidecar' else root
    if mode == 'ambiguous':
        risks.add('业务根与独立目录都有协作记录。先确认正式看板和交接来源，避免覆盖。')
    if mode == 'none':
        if info['root_files'] or info['sidecar_files']:
            risks.add('发现既有协作文件，但没有确认一套完整工作区。保留已有规则并核对冲突。')
        if not modules and stats['visited'] == 0:
            advice.append('当前目录为空。从独立母版预演 init --mode new，先确认项目名和第一条验收流程。')
        else:
            advice.append('旧项目优先从独立母版预演 init --mode sidecar，检查目标和规则冲突后再决定是否写入。')
    if info['missing']:
        risks.add('协作入口或项目文档有缺项。请逐项判断是否适用，保留已有记录。')
    if mode == 'none' and info['sidecar_files']:
        advice[0] = '已有独立目录。先核实其来源，必要时从备份恢复相应看板，勿重复初始化。'
    if mode in ('root', 'sidecar'):
        advice.append('先运行 check 核对文档和任务，再用 doctor 核对版本与环境。')
    if TRACE in info['present'] and mode != 'ambiguous':
        try:
            rows = table(contents(safe(selected, TRACE), stats), COLUMNS)
            stats['trace_rows'] = len(rows)
            if not rows and modules:
                risks.add('尚无业务追踪行，代码与需求、验收的对应关系待补。')
            if any(not split(row[7]) or not split(row[6]) for row in rows):
                risks.add('部分追踪行没有实现路径或验收编号。请按实际开发阶段核对。')
            if any(not exists(selected, name) for row in rows for name in split(row[7])):
                risks.add('追踪行包含未找到的实现文件。请核实路径、协作根和提交状态。')
            if any(m['apis'] for m in modules.values()) and not any(split(r[4]) for r in rows):
                risks.add('发现接口候选，但追踪矩阵缺少接口关联。')
            if stats['tables'] and not any(split(r[5]) for r in rows):
                risks.add('发现建表声明，但追踪矩阵缺少数据对象关联。')
        except (OSError, ValueError):
            unknown.add('追踪矩阵格式或内容无法确认，请检查表头、标记和读取范围。')
    else:
        unknown.add('无法确认需求、实现、接口、数据与验收之间的关联。')
    if not modules:
        unknown.add('未发现受支持的工程信号。目录可能为空，也可能采用未覆盖的布局。')
    if modules and not any(m['tests'] for m in modules.values()):
        risks.add('未找到常见测试文件。请确认是否另有测试仓库或特殊命名，优先补一条关键路径回归测试。')
    if stats['sql_without_comments']:
        risks.add('部分建表文件未发现 COMMENT 语法，字段含义与数据字典待核对。')
    if not any(m['entries'] for m in modules.values()):
        unknown.add('未找到明确启动入口，可能是依赖库、聚合模块或约定式启动。')
    if history['state'] != 'local':
        unknown.add('Git 历史未知。可能尚无仓库、没有提交、采用工作树或本机 Git 不可用。')
    if history['shallow']:
        unknown.add('本地为浅克隆，提交数仅覆盖本机已取得的历史。')
    if stats['limited'] or stats['unreadable'] or stats['nested']:
        unknown.add('部分目录、文件或嵌套仓库未完整分析。请拆分模块复查，数量仅为已识别部分。')
    if stats['links'] or stats['redacted']:
        unknown.add('部分链接、特殊文件或无法安全展示的动态路径已跳过。')
    advice.extend(('逐模块确认真实入口、部署方式和数据源。对照产品需求登记一条可测试的实现链路。',
                   '核对锁文件、构建插件和脚本实际内容，确认授权与隔离环境后再选用命令。'))
    return risks, unknown, advice


def scan_project(root: str | Path = ROOT) -> dict:
    """供上下文和面板复用。只返回可序列化字段，不创建文件。"""
    root = roots(root)
    stats = dict(visited=0, bytes=0, excluded=0, links=0, nested=0, unreadable=0, limited=False,
                 redacted=0, tables=0, sql_without_comments=0, trace_rows=None)
    info = collaboration(root)
    files = source_files(root, info, stats)
    markers = {p.parent for p in files if p.name.lower() in MARKERS}
    modules = {}
    for p in files:
        parent = module_for(p, root, markers)
        if parent not in modules:
            if len(modules) >= LIMIT_MODULES:
                stats['limited'] = True
                continue
            modules[parent] = {field: set() for field in [*FIELDS, '_signals']}
        analyze(p, root, parent, modules[parent], stats)
    try:
        history = git_summary(root)
    except (OSError, ValueError, RuntimeError):
        history = {'commits': None, 'shallow': None, 'state': 'unknown'}
    risks, unknown, advice = review(root, info, modules, stats, history)
    data, union = [], {field: set() for field in FIELDS}
    for base in sorted(modules):
        m = modules[base]
        inherited = set()
        for folder in base.parents:
            if folder in modules:
                inherited = modules[folder]['managers'] & JS_MANAGERS
                if inherited:
                    break
            if folder == root:
                break
        finalize(m, inherited, risks, unknown)
        for field in FIELDS:
            union[field].update(m[field])
        data.append({'path': base.relative_to(root).as_posix(),
                     **{k: sorted(m[k])[:LIMIT_ITEMS] for k in FIELDS}})
    stats['modules'] = len(data)
    for key in ('entries', 'tests', 'pages', 'apis', 'routes', 'controllers', 'routers'):
        stats[key] = len(union[key])
    if any(len(s) > LIMIT_ITEMS for s in union.values()):
        unknown.add('单项列表只展示前 100 条。统计仍使用扫描范围内的全部匹配。')
    if modules and not union['databases']:
        unknown.add('数据库类型待核实，可能由外部服务或运行时注入。')
    if union['apis'] or union['routes']:
        unknown.add('路径为声明片段。网关、嵌套前缀、鉴权、请求方法与运行时注册需另行验证。')
    if union['tests']:
        unknown.add('测试数量按文件计，不代表用例数量、执行结果或覆盖率。')
    types = union['roles'] - {'构建或配置', '程序或库（用途待核实）'}
    return {'schema': 1, 'name': root.name if public(root.name) else '名称已隐藏',
            'project_type': '、'.join(sorted(types or union['roles'])) or '待核实',
            'stats': stats, 'git': history, 'collaboration': info, 'modules': data,
            **{k: sorted(union[k])[:LIMIT_ITEMS] for k in FIELDS},
            'risks': sorted(risks), 'uncertainties': sorted(unknown), 'suggestions': advice}


def render_markdown(report: dict) -> str:
    """仅渲染 scan_project 生成的报告。"""
    s, c, g = report['stats'], report['collaboration'], report['git']
    mode = {'root': '业务根', 'sidecar': '独立目录 .ai-kit', 'ambiguous': '两套记录并存', 'none': '未确认接入'}
    lines = ['# 智能项目扫描', '', '## 项目概况', '',
             '项目目录为 `' + report['name'] + '`，类型候选为' + report['project_type'] + '。',
             '', '仅做本地静态分析，未执行项目命令、测试或安装。数字为候选数量，零表示未识别，实际范围待核实。',
             '', '| 模块 | 接口 | 建表声明 | 页面文件 | 前端路由 | 测试文件 | 本地 HEAD 可达提交 |',
             '| --- | --- | --- | --- | --- | --- | --- |',
             '| ' + ' | '.join(str(s[k]) for k in ('modules', 'apis', 'tables', 'pages', 'routes', 'tests'))
             + ' | ' + str(g['commits'] if g['commits'] is not None else '待核实') + ' |',
             '', '## 协作文件', '', '接入位置为' + mode[c['mode']] + '。', '']

    def add(title, values):
        lines.append('- **' + title + '**　' + ('、'.join('`' + x + '`' for x in values) or '未识别'))

    add('业务根已有', c['root_files'])
    add('独立目录已有', c['sidecar_files'])
    if c['missing']:
        add('所选位置缺少', c['missing'])
    else:
        lines.append('- **所选位置缺少**　清单内的文件都已找到，内容质量待核实。')
    lines.extend(['', '## 模块与工程线索', '',
                  '命令按各模块目录列出，仅作人工核对。执行可能触发脚本、网络请求或改变本机状态。'])
    if not report['modules']:
        lines.extend(['', '尚未识别模块。'])
    for m in report['modules']:
        lines.extend(['', '### `' + m['path'] + '`', ''])
        for key, label in zip(FIELDS, LABELS):
            if m[key]:
                add(label, m[key])
    for key, title in [('risks', '待处理的问题'), ('uncertainties', '待核实的范围'), ('suggestions', '建议下一步')]:
        lines.extend(['', '## ' + title, ''])
        lines.extend('- ' + x for x in report[key] or ['本次扫描未观察到明确线索。'])
    lines.extend(['', '## 读取范围', '',
                  '检查了 {visited} 个目录项，按规则排除 {excluded} 项，跳过链接或特殊文件 {links} 项、嵌套仓库 {nested} 个，无法解析或读取 {unreadable} 项。'.format(**s),
                  '数量统计依赖命名和静态声明，不能证明代码完整、测试通过或同步成功。', ''])
    return '\n'.join(lines)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        fail()


def fail():
    msg = '未完成扫描。请核对业务目录、参数及输出目标，输出应为业务根内已有目录下尚未使用的 .md 相对路径。'
    print(dump({'status': 'error', 'errors': [msg]}) if '--json' in sys.argv else msg)
    raise SystemExit(2)


def main():
    p = Parser(description=__doc__, allow_abbrev=False)
    p.add_argument('--root', type=Path, default=ROOT, help='业务根或其中的 .ai-kit，允许未接入项目')
    p.add_argument('--json', action='store_true', help='用 JSON 输出同一份扫描结果')
    p.add_argument('--output', help='按业务根相对路径独占新建 Markdown 报告')
    args = p.parse_args()
    try:
        root = roots(args.root)
        result = scan_project(root)
        markdown = render_markdown(result)
        if args.output is not None:
            rel = args.output.replace('\\', '/') if os.name == 'nt' else args.output
            dest = safe(root, rel)
            if (dest.suffix.lower() != '.md' or any(part.startswith('.') or part.lower() in SKIP
                                                    for part in rel.split('/'))
                    or rel.lower() in {s.lower() for s in COLLAB} or not public(rel)
                    or not dest.parent.is_dir()):
                raise ValueError()
            with dest.open('x', encoding='utf-8', newline='\n') as f:
                f.write(markdown)
        print(dump(result) if args.json else markdown)
    except (OSError, ValueError, TypeError, RuntimeError):
        fail()


if __name__ == '__main__':
    main()
