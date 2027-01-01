"""模板内部共用模块。默认配置为 YAML 1.2 的 JSON 子集，无需额外依赖。"""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from collections import Counter
ROOT = Path(__file__).resolve().parent.parent
VERSION = '2.0.0'
STACKS = 'java spring-boot mybatis-plus vue3 react python android mysql redis docker'.split()
BOARD, FOCUS, HANDOFF = ('ai/TASK_BOARD.md', 'ai/CURRENT_STATUS.md', 'ai/HANDOFF.md')
TRACE, REGISTER = ('docs/00-project/TRACEABILITY.md', 'docs/00-project/ARTIFACTS.md')
HEAD = '任务 阶段 名称 依赖 状态 负责人 验收 证据 说明'.split()
COLUMNS = '需求 功能 任务 原型 接口 数据 验收 实现 说明'.split()
REG = '编号 名称 文件'.split()
STATES = '未开始 进行中 待验收 已完成 阻塞 已取消'.split()
MISSING = {'', '-', '无', '待定', '待填写', '待认领', '待补', '暂无', 'TODO'}
REQUIRED = ['AGENTS.md', 'CLAUDE.md', 'project.yaml', BOARD, FOCUS, HANDOFF, TRACE, REGISTER]
REQUIRED += ['ai/' + k + '.md' for k in 'PROJECT_CONTEXT DEVELOPMENT_PLAN PROGRESS NEXT_STEPS KNOWN_ISSUES DECISIONS DO_NOT_CHANGE ASSUMPTIONS MEMORY'.split()]
REQUIRED += ['scripts/' + k + '.py' for k in 'kit add-feature check-project check-progress generate-context update-task save-handoff'.split()]
for io in (sys.stdout, sys.stderr):
    if hasattr(io, 'reconfigure'):
        io.reconfigure(encoding='utf-8')

def TODAY():
    return dt.datetime.now().astimezone().isoformat(timespec='seconds')

def entry(fn):
    try:
        sys.exit(fn() or 0)
    except (ValueError, KeyError, OSError, RecursionError, ImportError) as exc:
        print('未完成：' + str(exc), file=sys.stderr)
        sys.exit(2)

def workspace(folder):
    root = Path(folder).resolve()
    if root.name != '.ai-kit' and safe(root, '.ai-kit/' + BOARD).is_file():
        if safe(root, BOARD).is_file():
            raise ValueError('发现两套协作看板，请明确指定要操作的协作目录')
        return root / '.ai-kit'
    return root


def cli(label):
    p = argparse.ArgumentParser(allow_abbrev=False, description=label)
    p.add_argument('--root', type=workspace, default=ROOT, help='协作根或独立子目录所在的业务根，默认脚本目录上一级')
    return p

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)

def clean(v, k='内容', maxlen=500):
    if not isinstance(v, str) or not v.strip() or any((ord(x) < 32 or x == '|' for x in v)) or (len(v) > maxlen) or ('<!--' in v):
        raise ValueError(f'{k} 需要非空单行，最长{maxlen}字符，不能含竖线或注释标记')
    return v.strip()

def pairs(items):
    d = {}
    for k, v in items:
        if not isinstance(k, str) or k in d:
            raise ValueError('请检查配置的键类型及重复键')
        d[k] = v
    return d


# 发行示例优先走无依赖解析；缩进式配置使用可选的安全加载器。
def parse_config(path):
    raw = path.read_text(encoding='utf-8-sig')
    if len(raw) > 65536:
        raise ValueError('配置过大')
    try:
        return json.loads(raw, object_pairs_hook=pairs)
    except json.JSONDecodeError as e:
        if raw.strip().startswith('{'):
            raise ValueError(f'请检查配置第{e.lineno}行的双引号和逗号') from e
    try:
        import yaml
    except ImportError as e:
        raise ValueError('缩进式 YAML 需要 PyYAML；随包配置写法无需依赖') from e

    class Loader(yaml.SafeLoader):

        def construct_mapping(self, node, deep=False):
            return pairs(self.construct_pairs(node, deep=deep))
    try:
        return yaml.load(raw, Loader=Loader)
    except yaml.YAMLError as e:
        raise ValueError('请检查 YAML 缩进或标量类型') from e
RESERVED = {'con', 'prn', 'aux', 'nul', *['com' + str(i) for i in range(1, 10)], *['lpt' + str(i) for i in range(1, 10)]}


# 先核对键、类型和语言偏好，避免配置项拼错后无声失效。
def config(data):

    def keys(o, s):
        if not isinstance(o, dict) or set(o) != set(s.split()):
            raise ValueError('配置必须精确包含字段：' + s)
    keys(data, 'template_version project technology ai development')
    if data['template_version'] != VERSION:
        raise ValueError('模板版本不匹配')
    p, t, a, d = [data[k] for k in 'project technology ai development'.split()]
    keys(p, 'name code description version language')
    keys(t, 'standards notes')
    keys(a, 'response_language comment_language auto_update_documents auto_update_progress auto_generate_handoff auto_commit auto_push context_chars')
    keys(d, 'test_required prototype_required api_document_required database_comment_required')
    for k, v in list(p.items()) + [('notes', t['notes'])] + [(k, a[k]) for k in ('response_language', 'comment_language')]:
        if clean(v, k, 1000) != v:
            raise ValueError('请去除首尾空格：' + k)
    if not re.fullmatch('[a-z][a-z0-9-]{0,62}', p['code']) or p['code'] in RESERVED:
        raise ValueError('项目代号以小写英文字母开头，仅小写英文字母、数字和短横线，避开保留名')
    stacks = t['standards']
    if not isinstance(stacks, list) or any((x not in STACKS for x in stacks)) or len(set(stacks)) != len(stacks):
        raise ValueError('技术规范需为无重复数组，可选 ' + ', '.join(STACKS))
    if type(a['context_chars']) != int or not 1000 <= a['context_chars'] <= 30000:
        raise ValueError('context_chars 应为1000至30000的整数')
    if any((type(v) != bool for v in list(d.values()) + [a[k] for k in a if k.startswith('auto_')])):
        raise ValueError('配置开关必须是布尔值')
    if a['auto_commit'] or a['auto_push']:
        raise ValueError('不支持自动提交和推送，设为 false')
    return data

def linklike(path):
    return path.is_symlink() or (os.name == 'nt' and path.exists() and bool(getattr(path.lstat(), 'st_file_attributes', 0) & 1024))


# 仅接受协作根之内的相对文件，避免链接把读写指向其他项目。
def safe(root, rel):
    q = root
    if not rel or any((x in rel for x in ('\\', ':', '\x00'))):
        raise ValueError('需要正斜杠相对路径：' + rel)
    for x in rel.split('/'):
        if x.lower() in ('', '.', '..', '.git') or x.endswith((' ', '.')) or x.split('.')[0].lower() in RESERVED:
            raise ValueError('路径越界或名称不可移植：' + rel)
        q = q / x
        if linklike(q):
            raise ValueError('不跟随符号链接或联接：' + rel)
    return q

def read(root, path):
    return safe(root, path).read_text(encoding='utf-8-sig')

def load(root):
    return config(parse_config(safe(root, 'project.yaml')))

def split(s):
    return [] if s in MISSING else [x.strip() for x in s.split(',')]

def grid(head, rows):
    return '\n'.join(('| ' + ' | '.join(r) + ' |' for r in [head, ['---'] * len(head), *rows]))


# 限定注释范围，允许同一份 Markdown 在表格之外自由记录中文说明。
def table(raw, head):
    if raw.count('<!-- DATA -->') != 1 or raw.count('<!-- END -->') != 1 or raw.index('<!-- DATA -->') > raw.index('<!-- END -->'):
        raise ValueError('表格缺唯一 DATA 与 END 标记')
    lines = raw.split('<!-- DATA -->')[1].split('<!-- END -->')[0].strip().splitlines()
    cells = []
    for line in lines:
        row = [x.strip() for x in line.strip()[1:-1].split('|')]
        if not line.strip().startswith('|') or not line.strip().endswith('|') or len(row) != len(head) or (not all(row)):
            raise ValueError('表格列数或格式错误，空格位填短横线：' + line[:60])
        cells.append(row)
    if len(cells) < 2 or cells[0] != head or (not all((re.fullmatch(':?-{3,}:?', x) for x in cells[1]))):
        raise ValueError('请保留表头及分隔线：' + ' '.join(head))
    return cells[2:]


# 只重写机器维护的表格，保留其他历史内容。
def replace_grid(raw, head, rows):
    return raw.split('<!-- DATA -->')[0] + '<!-- DATA -->\n' + grid(head, rows) + '\n<!-- END -->' + raw.split('<!-- END -->')[1]


# 用严格匹配防止页面示例被误认为当前焦点。
def focus(raw):
    ids = re.findall('^当前任务：(T-[0-9]{3,}|无)$', raw, re.M)
    if len(ids) != 1:
        raise ValueError('须有且仅有一行 当前任务：T-001 或 当前任务：无')
    return ids[0]


# 校验当前关系图，不根据行序推断进度或历史状态。
def invalid_pass(method, result):
    """只拦截明确矛盾或留空，不能替代审核人判断覆盖范围。"""
    for v in (method.strip(), result.strip()):
        if v in MISSING or len(v) < 2 or re.search(
                r'〈[^〉]*〉|【(?:待填|待补|请填|替换|实际|填写|命令|结果)[^】]*】|^(?:未执行|未测试|未运行|未通过|失败|阻塞|未验证|TODO\b)', v, re.I):
            return True
    return bool(re.search(r'^(?:fail(?:ed)?|failure|error)\b|(?<!\d)[1-9][0-9]*\s*(?:failed\b|(?:项|个)?失败)|'
                          r'(?:测试|构建|检查|验收)(?:结果[:：])?(?:失败|未通过)|'
                          r'(?:退出码|exit\s*code|failures?|errors?|失败数)\s*[:：=]?\s*-?[1-9]', result, re.I))


def check_board(root, rows):
    errors = []
    tasks = {v[0]: v for v in rows}
    if not rows:
        errors.append('看板没有任务')
    if len(tasks) != len(rows):
        errors.append('任务号重复')
    for k, stage, name, deps, state, owner, qa, ev, note in rows:
        if not re.fullmatch('T-[0-9]{3,}', k):
            errors.append(k + ' 任务号错误')
        if state not in STATES:
            errors.append(k + ' 未知状态')
        if name in MISSING or stage in MISSING:
            errors.append(k + ' 缺名称或阶段')
        if state in ('进行中', '待验收', '已完成') and owner in MISSING:
            errors.append(k + ' 缺负责人')
        if state in ('阻塞', '已取消') and note in MISSING:
            errors.append(k + ' 缺原因')
        if state != '已取消' and (not split(qa)):
            errors.append(k + ' 缺验收号')
        if any((not re.fullmatch('QA-[0-9]{3,}', x) for x in split(qa))):
            errors.append(k + ' 验收号错误')
        for dep in split(deps):
            if dep not in tasks:
                errors.append(k + ' 未知依赖 ' + dep)
            elif state in ('进行中', '待验收', '已完成') and tasks[dep][4] != '已完成':
                errors.append(k + ' 前置任务未完成 ' + dep)
        if state == '已完成':
            if not ev.startswith('ai/sessions/') or not ev.endswith('.md') or (not safe(root, ev).is_file()):
                errors.append(k + ' 缺少会话验收证据')
            else:
                body = read(root, ev)
                if not all((re.search('(?<![\\w-])' + re.escape(x) + '(?![\\w-])', body) for x in [k, *split(qa)])) or not all((re.search(p, body, re.M) for p in ['^验收结论：通过$', '^验证方式：\\S.+', '^实际结果：\\S.+'])):
                    errors.append(k + ' 证据缺少任务号、验收号、验证方式、实际结果或通过结论')
                else:
                    verdicts = re.findall(r'^验收结论：(.+)$', body, re.M)
                    if verdicts != ['通过'] or invalid_pass(
                            re.search(r'^验证方式：(.+)$', body, re.M)[1],
                            re.search(r'^实际结果：(.+)$', body, re.M)[1]):
                        errors.append(k + ' 通过记录含矛盾结果、未执行或占位符')
    # 逐轮移除没有剩余前置的节点，余下的为依赖环及受影响节点。
    pending = {k: set(split(x[3])) & set(tasks) for k, x in tasks.items()}
    while pending:
        ready = {k for k, v in pending.items() if not v}
        if not ready:
            errors.append('循环依赖或受其影响：' + ', '.join(pending))
            break
        pending = {k: v - ready for k, v in pending.items() if k not in ready}
    return errors


# 按有效任务条数等权计算。可开始任务要求前置均已完成。
def stats(rows):
    c = Counter((x[4] for x in rows))
    n = len(rows) - c['已取消']
    done = {x[0] for x in rows if x[4] == '已完成'}
    return {'状态': {s: c[s] for s in STATES}, '有效任务': n, '完成率': f'{100 * len(done) / n:.1f}%' if n else '不适用', '可开始': [x[0] for x in rows if x[4] == '未开始' and set(split(x[3])) <= done], '进行中': [x[0] for x in rows if x[4] == '进行中'], '阻塞': [x[0] for x in rows if x[4] == '阻塞']}

def commit_files(root, edits, before):
    """排斥同类脚本并发，写入前比较原文，失败时尽力恢复。"""
    paths = {p: safe(root, p) for p in edits}
    lock = root / '.ai-kit.lock'

    def put(path, value):
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=path.parent, delete=False) as fp:
            tmp = Path(fp.name)
            fp.write(value)
        try:
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
    changed = []
    with lock.open('x', encoding='utf-8') as f:
        f.write(str(os.getpid()))
    try:
        for p, q in paths.items():
            if (read(root, p) if q.exists() else None) != before[p]:
                raise ValueError('文件刚刚已改变：' + p)
        for p, q in paths.items():
            if before[p] is None:
                q.parent.mkdir(parents=True, exist_ok=True)
                with q.open('x', encoding='utf-8', newline='\n') as f:
                    f.write(edits[p])
            else:
                put(q, edits[p])
            changed.append(p)
    except Exception:
        for p in reversed(changed):
            if before[p] is None:
                paths[p].unlink(missing_ok=True)
            else:
                put(paths[p], before[p])
        raise
    finally:
        lock.unlink(missing_ok=True)

def ensure_workspace(root):
    if (root / 'scripts/distribution.json').exists():
        raise ValueError('这是发行母版，请先初始化到独立目录，在项目副本中操作')


# 同时支持现有磁盘文件和预演修改，新内容先验证再写回。
def validate(root, overrides=None):
    data = load(root)
    errors = []
    warnings = []
    overrides = overrides or {}

    def current(p):
        return overrides[p] if p in overrides else read(root, p)
    additional = []
    if (root / 'aikit.py').exists() or (root / '.ai-template/baseline.json').exists() or (root / 'scripts/memory.py').exists():
        additional = ['aikit.py', 'scripts/memory.py', 'scripts/quality.py', 'scripts/doctor.py', 'scripts/upgrade.py']
    for path in REQUIRED + additional + ['standards/' + s + '/README.md' for s in data['technology']['standards']]:
        if not safe(root, path).is_file():
            errors.append('缺文件 ' + path)
    if errors:
        return (errors, warnings, {})
    for ff, markers in [(FOCUS, ['ACTION', 'DONE']), (HANDOFF, ['ACTION', 'DONE', 'SESSION', 'ENDSESSION'])]:
        content = current(ff)
        marks = ['<!-- ' + x + ' -->' for x in markers]
        indices = [content.find(x) for x in marks]
        if any((content.count(x) != 1 for x in marks)) or indices != sorted(indices):
            errors.append(ff + ' 自动维护标记缺失、重复或错序')
    rows = table(current(BOARD), HEAD)
    errors.extend(check_board(root, rows))
    tasks = {r[0]: r for r in rows}
    fcur = focus(current(FOCUS))
    hcur = focus(current(HANDOFF))
    if fcur != hcur:
        errors.append('CURRENT_STATUS 与 HANDOFF 的当前任务不一致')
    if fcur != '无' and fcur not in tasks:
        errors.append('当前任务不存在 ' + fcur)
    if fcur in tasks and tasks[fcur][4] in ('已完成', '已取消'):
        errors.append('焦点指向已关闭任务')
    if fcur == '无' and any((x[4] == '进行中' for x in rows)):
        errors.append('有进行中任务但没有焦点')
    reg = table(current(REGISTER), REG)
    # 登记簿只验证编号与文件标题，不对正文作语义判断。
    known = {}
    used = set()
    drafts = set()
    for key, name, file in reg:
        if not re.fullmatch('(R|F|QA|API|DB)-[0-9]{3,}', key):
            errors.append('编号格式错误 ' + key)
        if key in known:
            errors.append('登记号重复 ' + key)
        known[key] = file
        if not file.endswith('.md') or not (safe(root, file).is_file() or file in overrides):
            errors.append(key + ' 登记文件不存在 ' + file)
        elif not re.search('^#{1,6}\\s+' + re.escape(key) + '(?:\\s|$)', current(file), re.M):
            errors.append(key + ' 缺同编号标题 ' + file)
        elif '〈' in current(file) and '〉' in current(file):
            drafts.add(key)
    for row in rows:
        for x in split(row[6]):
            if x not in known:
                errors.append(row[0] + ' 验收未登记 ' + x)
            used.add(x)
    tr = table(current(TRACE), COLUMNS)
    if len({(r[1], r[2]) for r in tr}) != len(tr):
        errors.append('功能与任务组合重复，合并同一行')
    if not tr and tasks.get('T-002', [''] * 5)[4] == '已完成':
        errors.append('首条需求设计已标完成但追踪矩阵为空')
    for req, fun, k, proto, api, db, qa, impl, note in tr:
        if k not in tasks:
            errors.append('未知任务 ' + k)
            continue
        status = tasks[k][4]
        if not split(req) or not split(fun) or (not split(qa)):
            errors.append(k + ' 需求、功能、验收均必填')
        if len(split(fun)) != 1:
            errors.append(k + ' 每行只写一个功能号')
        for prefix, field in (('R', req), ('F', fun), ('API', api), ('DB', db), ('QA', qa)):
            for x in split(field):
                if not x.startswith(prefix + '-') or x not in known:
                    errors.append(k + ' 编号未登记或类型不符 ' + x)
                used.add(x)
        pending = sorted(drafts.intersection(split(req) + split(fun) + split(api) + split(db) + split(qa)))
        if pending:
            (errors if status in ('待验收', '已完成') else warnings).append(k + ' 设计含未替换的模板占位符 ' + ','.join(pending))
        if not set(split(qa)) <= set(split(tasks[k][6])):
            errors.append(k + ' 矩阵验收不在任务中')
        if status == '已完成' and (not split(impl)):
            errors.append(k + ' 已完成需求未列实现路径')
        for path in split(impl) + split(proto):
            if not safe(root, path).is_file():
                errors.append(k + ' 文件不存在 ' + path)
        for option, field in (('prototype_required', proto), ('api_document_required', api)):
            if data['development'][option] and (not split(field)) and (not re.search('豁免：\\S+', note)):
                (errors if status in ('待验收', '已完成') else warnings).append(k + ' 配置要求 ' + option + '，缺少关联或豁免原因')
    for k in sorted(set(known) - used):
        warnings.append('尚未引用 ' + k)
    if not tr:
        warnings.append('尚无业务追踪行，当前仅能核对基础任务')
    for p in ('AGENTS.md', 'CLAUDE.md'):
        if 'ai/TASK_BOARD.md' not in current(p) and '@AGENTS.md' not in current(p):
            warnings.append(p + ' 需人工合并项目指令')
    if (root / '.ai-template/merge').is_dir() and any((root / '.ai-template/merge').glob('*.suggestion.md')):
        warnings.append('存在旧项目合并建议，请核对 .ai-template/merge')
    if (root / 'AGENTS.override.md').is_file():
        warnings.append('发现覆盖入口，核对 AGENTS.override.md 的实际生效规则')
    # 延迟加载可选扩展，只校验附加映射本身，不运行影响分析或 Git。
    ext = 'ai/trace.json'
    try:
        if safe(root, ext).exists() or ext in overrides:
            from impact import extension
            mapping = extension(root, overrides.get(ext))
            for key in sorted(mapping.keys() - tasks.keys()):
                warnings.append(ext + ' 指向未登记任务 ' + key)
    except (ValueError, TypeError, OSError, RecursionError, ImportError):
        errors.append(ext + ' 无法校验，请检查工具、JSON 结构、重复项、字段和相对路径')
    if 'ai/team.json' in overrides or safe(root, 'ai/team.json').exists():
        from team import audit_team
        audit_team(root, rows, overrides, errors, warnings)
    if safe(root, 'ai/memory/USER_PREFERENCES.md').exists():
        from knowledge import project_values
        try:
            project_values(root)
        except (ValueError, OSError):
            errors.append('项目偏好区损坏，请核对 ai/memory/USER_PREFERENCES.md')
    from quality import audit_quality
    audit_quality(root, rows, tr, known, errors, warnings)
    return (errors, warnings, {'项目': data['project']['name'], '焦点': fcur, '任务数': len(rows), '登记数': len(known), '追踪行': len(tr)})
