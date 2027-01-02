"""通用 AI 产品经理与本地产品审核。提供六段提示词，不调用模型、不替用户批准。"""
from __future__ import annotations

import argparse
import hashlib
from html import escape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
from kit import (ROOT, BOARD, HEAD, TRACE, COLUMNS, REGISTER, REG, TODAY, commit_files,
                 dump, ensure_workspace, entry, linklike, load, pairs, read,
                 replace_grid, safe, table, validate, workspace)

INDEX = 'ai/product.json'
BASE = 'docs/00-project/product'
FIELDS = ('name', 'idea', 'audience', 'pain', 'value', 'business', 'platform', 'constraints', 'competition')
ITEM = ('id', 'name', 'priority', 'description', 'acceptance')
LABEL = {'inactive': '未启用产品审核，沿用原有项目流程。',
         'draft': '等待用户审核原型。仅可做需求、方案、原型与评审工作，暂不开发。',
         'approved': '原型已确认。请先生成并核对开发资料，暂不编码。',
         'ready': '已核对产品基线、原型及首批任务映射。仅按确认范围和任务依赖开发。',
         'stale': '产品基线、文档或任务映射已变化。请核对并恢复或重新送审，暂不开发。',
         'invalid': '产品审核记录损坏或不完整。请从可信记录恢复，暂不开发。'}


class Stale(ValueError):
    """曾经登记的输入或输出与核对时不同。"""


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def source(path, maximum):
    """限制为独立、可移植的 UTF-8 文本，摘要不受 Windows 检出换行影响。"""
    require(not any(linklike(p) for p in (path, *path.parents)), '审核资料不能使用链接或联接')
    require(path.is_file() and path.stat().st_nlink == 1, '需要独立普通文件 ' + path.name)
    with path.open('rb') as f:
        raw = f.read(maximum + 1)
    require(0 < len(raw) <= maximum and b'\0' not in raw, '空文件、超出上限或包含二进制内容 ' + path.name)
    return raw.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def string(value, key, limit=5000, optional=False):
    require(isinstance(value, str) and (optional or value.strip()) and len(value) <= limit
            and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]', value),
            f'{key} 需要有效文字，最多 {limit} 字')
    return value


def decode(raw):
    obj = json.loads(raw, object_pairs_hook=pairs)
    require(isinstance(obj, dict), '需要 JSON 对象')
    return obj


def parse_plan(raw):
    p = decode(raw)
    require(p.get('format') == 'ai-kit-product/1', '方案 format 应为 ai-kit-product/1，参见 scripts/AI产品经理.md')
    for k in FIELDS:
        string(p.get(k), k, 100 if k == 'name' else 5000)
    string(p.get('feedback', ''), 'feedback', optional=True)
    history = p.get('history', [])
    require(isinstance(history, list) and len(history) <= 100, 'history 必须为不超过 100 条的数组')
    for event in history:
        string(event, '历史记录', 2000)
    features = p.get('features')
    require(isinstance(features, list) and 1 <= len(features) <= 60, '需要 1 至 60 项功能')
    ids = set()
    for row in features:
        require(isinstance(row, dict), '功能须为对象')
        for key in ITEM:
            string(row.get(key), key, 100 if key == 'name' else 2000)
        require(re.fullmatch(r'F-[0-9]{1,9}', row['id']) and row['id'] not in ids, '功能编号无效或重复')
        ids.add(row['id'])
        require(row['priority'] in ('P0', 'P1', 'P2'), '优先级应为 P0、P1 或 P2')
    require(any(row['priority'] == 'P0' for row in features), '请至少选一项首版 P0 功能')
    return p


def read_plan(path):
    require(path.suffix.lower() == '.json', '需要 .json 方案')
    text = source(path.absolute(), 2 * 1024 * 1024)
    return text, parse_plan(text)


def pairing(p):
    """生成配对标记。只用于避免误选两轮文件，审批前后另核对两个全文的 SHA-256。"""
    values = [p[k] for k in FIELDS] + [[[row[k] for k in ITEM] for row in p['features']]]
    data = json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode()
    value = 2166136261
    for b in data:
        value = ((value ^ b) * 16777619) & 0xffffffff
    return f'{value:08x}'


class Markers(HTMLParser):
    def __init__(self):
        super().__init__()
        self.keys = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('name') == 'ai-kit-plan':
            self.keys.append(values.get('content'))
        if 'data-feature' in values:
            self.ids.add(values['data-feature'])


def match(p, html):
    tags = Markers()
    try:
        tags.feed(html)
        tags.close()
    except (AssertionError, ValueError) as exc:
        raise ValueError('原型文件无法解析，请重新导出') from exc
    require(tags.keys == [pairing(p)], '原型与方案版本不一致，请对照 product pair 的结果核对原件和方案')
    require(tags.ids == {f['id'] for f in p['features']}, '原型功能清单与方案不符，请核对全部编号')


def md(value):
    """把输入作为纯文本，防止用户内容改变 Markdown 结构和看板列。"""
    text = escape(' '.join(value.split()), quote=False)
    for c in '|[]`*_~!\\':
        text = text.replace(c, '&#' + str(ord(c)) + ';')
    return text


def slot(n):
    return f'{BASE}/v{n:03}'


def get(root, name, limit=2 * 1024 * 1024):
    return source(safe(root, name), limit)


def read_bound(root, filename, expected, limit=2 * 1024 * 1024):
    try:
        raw = get(root, filename, limit)
    except (OSError, ValueError) as exc:
        raise Stale('无法读取 ' + filename) from exc
    if digest(raw) != expected:
        raise Stale('内容与已登记版本不一致 ' + filename)
    return raw


def checked_version(root, rec):
    """核对指定版本的原件，待审版本与生效版本各自绑定自己的批准。"""
    prefix = slot(rec['revision'])
    plan = parse_plan(read_bound(root, prefix + '/plan.json', rec['plan']))
    html = read_bound(root, prefix + '/prototype.html', rec['prototype'], 6 * 1024 * 1024)
    match(plan, html)
    if rec['status'] in ('approved', 'ready'):
        approval = decode(read_bound(root, prefix + '/approval.json', rec['approval']))
        require(all(approval.get(k) == rec[k] for k in ('project', 'plan', 'prototype', 'revision'))
                and approval.get('confirmed') is True and approval.get('reviewer')
                and approval.get('affected', []) == rec.get('affected', []), '审核记录不能用于当前方案')
    return plan


def state(root, *, recover=False):
    index = safe(root, INDEX)
    if not index.exists():
        base = safe(root, BASE)
        require(not base.exists() or base.is_dir() and not any(d.name.startswith('v') and d.name[1:].isdigit() and
                not linklike(d) and (d / 'REVIEW.md').is_file() and (d / 'plan.json').is_file() for d in base.iterdir()),
                '已有产品版本目录但索引缺失，先恢复 ai/product.json')
        return {'status': 'inactive', 'revision': 0}, None, None
    raw = get(root, INDEX)
    rec = decode(raw)
    status, n = rec.get('status'), rec.get('revision')
    require(rec.get('format') == 1 and type(n) is int and 0 <= n <= 999999 and
            status in ('draft', 'approved', 'ready'), '产品索引格式错误')
    require(rec.get('project') == load(root)['project']['code'], '审核记录与当前项目代号不符')
    require(isinstance(rec.get('history', {}), dict), '历史清单格式异常')
    latest = rec.get('latest', n)
    require(type(latest) is int and n <= latest <= 999999 and
            (latest == n or status == 'ready'), '产品最新修订号错误')
    require(not safe(root, slot(latest + 1)).exists(), '发现较新版本目录，请核对产品索引')
    if 'pending' in rec:
        pending = rec['pending']
        require(status == 'ready' and isinstance(pending, dict) and
                type(pending.get('revision')) is int and n < pending['revision'] == latest and
                pending.get('format') == 1 and 'pending' not in pending and
                pending.get('project') == rec['project'] and pending.get('status') in ('draft', 'approved'),
                '待审记录与生效版冲突')
    elif latest > n:
        require(safe(root, slot(latest) + '/WITHDRAWN.md').is_file(), '待审记录缺失，核对撤回历史')
    if not n:
        require(status == 'draft' and rec.get('idea'), '缺少初始想法')
        return rec, None, raw
    if recover and status != 'ready':
        return rec, None, raw
    plan = checked_version(root, rec)
    if status == 'ready':
        verify_mapping(root, rec, plan)
    return rec, plan, raw


def summary(root):
    """面板只拿安全状态，不嵌入原型、原始想法和审批人。"""
    try:
        rec, p, _ = state(root)
        key = rec['status']
        return {'status': key, 'message': LABEL[key], 'revision': rec['revision'],
                'name': p['name'] if p else '', 'tasks': rec.get('tasks', {}),
                'pending': pending_view(root, rec, p)}
    except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
        key = 'stale' if isinstance(exc, Stale) else 'invalid'
        return {'status': key, 'message': LABEL[key], 'revision': 0, 'name': '', 'tasks': {}, 'pending': {}}


def guard(root, task=None):
    s = summary(root)
    if s['status'] not in ('inactive', 'ready'):
        raise ValueError(s['message'] + ' 运行 python aikit.py product status')
    if task and s['status'] == 'ready' and task not in ('T-001', 'T-002', 'T-003') and task not in s['tasks'].values():
        raise ValueError('任务未登记在当前产品基线。若为新功能，请先更新产品方案和原型并送审。')


def number_for(task):
    require(isinstance(task, str) and re.fullmatch(r'T-[0-9]{3,6}', task), '产品任务编号损坏')
    return task[2:]


def feature_paths(task):
    n = number_for(task)
    return {k + '-' + n: f'docs/{directory}/{k}-{n}.md' for k, directory in
            [('R', '01-product'), ('F', '02-features'), ('QA', '10-testing')]}


def verify_mapping(root, rec, p):
    tasks = rec['tasks']
    prefix = slot(rec['revision'])
    scope = {f['id']: f for f in p['features'] if f['priority'] == 'P0'}
    require(isinstance(tasks, dict) and tasks.keys() == scope.keys() and
            len(set(tasks.values())) == len(tasks), 'P0 功能与任务对应关系不完整')
    board = {r[0]: r for r in table(read(root, BOARD), HEAD)}
    matrix = table(read(root, TRACE), COLUMNS)
    reg = {r[0]: r[2] for r in table(read(root, REGISTER), REG)}
    docs = rec['documents']
    require(isinstance(docs, dict) and set(docs) == set(DOCUMENTS), '产品开发资料清单不完整')
    for name, fingerprint in docs.items():
        read_bound(root, prefix + '/' + name, fingerprint)
    origins = rec.get('origins', {})
    require(isinstance(origins, dict) and origins.keys() <= tasks.keys(), '任务来源登记异常')
    checked = {}
    for feature, task in tasks.items():
        n = number_for(task)
        origin = origins.get(feature, rec['revision'])
        require(type(origin) is int and 0 < origin <= rec['revision'], '任务来源版本异常')
        if origin != rec['revision']:
            if origin not in checked:
                _, old_plan, _ = historical(root, rec, origin)
                checked[origin] = {f['id']: f for f in old_plan['features']}
            require(checked[origin].get(feature) == scope[feature], '复用功能与登记来源不符 ' + task)
        row = board.get(task)
        expected = [f'R-{n}', f'F-{n}', task, slot(origin) + '/prototype.html']
        links = [r for r in matrix if r[2] == task and r[1] == expected[1]]
        if (not row or row[2] != md(scope[feature]['name']) or f'QA-{n}' not in row[6].split(',')
                or len(links) != 1 or links[0][:4] != expected or f'QA-{n}' not in links[0][6].split(',')):
            raise Stale('缺少已确认的任务或关联 ' + task)
        for key, path in feature_paths(task).items():
            if reg.get(key) != path or not safe(root, path).is_file():
                raise Stale('登记文件缺失或已移动 ' + key)
            body = get(root, path)
            if not body.startswith('# ' + key + ' ') or md(scope[feature]['acceptance']) not in body:
                raise Stale('工作文档缺少标题或已确认验收条件 ' + key)


DOCUMENTS = ('PRD.md', 'FEATURES.md', 'UI.md', 'ARCHITECTURE.md', 'DATA.md',
             'API.md', 'RULES.md', 'TASKS.md', 'TESTS.md', 'TRACE.md')


def design(p, rec, config):
    """从同一份已核对数据派生评审基线和项目工作文档。未知技术选型保留待确认。"""
    rows = p['features']
    n, tasks = rec['revision'], rec['tasks']
    a = {k: md(p[k]) for k in FIELDS}
    stack = '、'.join(config['technology']['standards']) or '尚未选定，在现有工程中核对运行环境与可复用模块'
    source_title = f"《{a['name']}》第 {n} 版"
    note = (f"{source_title}的确认范围来自 [方案](plan.json) 和 [HTML 原型](prototype.html)。"
            "表中的原型编号用来回查界面。项目编号由现有看板顺延。P1、P2 仅列入后续候选。"
            "下列设计按确认范围生成，技术假设需由负责人和开发助手结合真实工程细化，尚无实现或通过记录。")
    bullets, tests, scheduled, mapping, details, model, contracts, screens = ([] for _ in range(8))
    work = {}
    for f in rows:
        ref, title, priority, goal, acceptance = [md(f[k]) for k in ITEM]
        bullets.append(f'| {ref} | {priority} | {title} | {goal} | {acceptance} |')
        kind = '首版可验收范围' if priority == 'P0' else '保留候选，首版不交付'
        details.append(f'### {ref} {title}\n\n{kind}。{goal}\n\n验收依据为 {acceptance}')
        screens.append(f'| {ref} | {title} | {a["platform"]} | {acceptance} | {kind} |')
        if ref not in tasks:
            mapping.append(f'| {ref} | {priority} | {title} | 暂不登记 | 暂不登记 | 暂不登记 | 暂不登记 |')
            continue
        t = tasks[ref]
        z = number_for(t)
        r, feature, qa = 'R-' + z, 'F-' + z, 'QA-' + z
        mapping.append(f'| {ref} | {priority} | {title} | {r} | {feature} | {t} | {qa} |')
        origin = rec.get('origins', {}).get(ref)
        if origin:
            scheduled.append(f'- {t}　{title}。沿用 v{origin:03} 首次登记的任务、工作文档、原型依据和当前状态。'
                             '请核对现有实现和证据，不要重做已完成范围。')
        else:
            scheduled.append(f'- {t}　{title}。先核对 {r} 和对应原型，再按 {feature} 实现最小闭环。'
                             f'以 {qa} 复测，保留实际结果和未覆盖项。')
        model.append(f'| {feature} | {title} | {goal} | {a["constraints"]} | 核实数据来源、最小保留字段和删除时机 |')
        contracts.append(f'| {feature} | {title} | {goal} | {acceptance} | 待核对本地调用或既有服务边界 |')
        test = (f'1. 在 {a["platform"]} 中使用脱敏样例，记录起始状态与输入。\n'
                f'2. 按原型 {ref} 执行「{title}」。操作目标为 {goal}\n'
                f'3. 逐项核对预期结果。{acceptance}\n'
                '4. 复测空数据、越界输入、重复操作和失败恢复，验证失败不会污染原状态。\n'
                '5. 对比本次修改前的已有行为。将环境、命令、结果和仍需人工检查的内容写进独立证据。')
        tests.append(f'### {qa} {title}\n\n{test}\n\n执行状态为未验证。')
        texts = {
            r: f'## 需求来源\n\n目标用户为 {a["audience"]}。主要困难为 {a["pain"]}。\n\n'
               f'目标价值为 {a["value"]}。本次只处理本条及其必要依赖，不把商业假设当成上线条件。',
            feature: f'## 操作与边界\n\n入口为原型 {ref}「{title}」，使用环境为 {a["platform"]}。\n\n'
                     '核对入口、初始状态、可执行操作和用户可见结果。输入无效时保留可恢复内容并给出明确提示，'
                     '重复操作按确认的业务语义处理。细化权限、数据存储和调用边界后再实现涉及这些依赖的操作。'
                     f'\n\n约束为 {a["constraints"]}。',
            qa: '## 验收步骤\n\n' + test + '\n\n尚未执行，不能将此文件当作通过证据。'
        }
        for code, dest in feature_paths(t).items():
            work[dest] = (f'# {code} {title}\n\n关联 {t}、{r}、{feature}、{qa}。对应{source_title}的原型编号 {ref}。'
                          f'参阅[本版基线](../00-project/product/v{n:03}/TRACE.md)。\n\n'
                          f'## 目标\n\n{goal}\n\n## 已确认验收条件\n\n{acceptance}\n\n{texts[code]}\n')
    def grid(header, records):
        return '| ' + header + ' |\n|' + ' --- |' * (header.count('|') + 1) + '\n' + '\n'.join(records)
    parts = [
        ('产品需求', f'## 最初想法\n\n{a["idea"]}\n\n## 使用者和痛点\n\n{a["audience"]}。{a["pain"]}\n\n'
         f'## 产品价值与商业假设\n\n{a["value"]}\n\n{a["business"]}\n\n## 替代方案与待验证信息\n\n'
         f'{a["competition"]}\n\n未经调研的判断只作为假设。访谈核对现有做法、使用频率、换用成本和付费意愿。\n\n'
         '## 首版与候选项\n\n' + grid('原型编号 | 优先级 | 名称 | 目标 | 验收条件', bullets)),
        ('功能详细设计', '## 范围说明\n\n只实现已确认的最小闭环。对每项补齐角色权限、输入、状态转换、'
         '失败恢复和边界条件，涉及业务规则调整时先回到产品评审。\n\n' + '\n\n'.join(details)),
        ('界面与交互', '## 入口和预期反馈\n\n' + grid('原型编号 | 入口 | 使用环境 | 核对结果 | 范围', screens)
         + '\n\n## 核对方法\n\n在目标屏宽检查首次进入、操作成功、无数据、异常与返回路径。逐项验证键盘焦点、'
         '可读性和内容溢出。原型中的样例、模拟结果和浏览器状态不可直接作为真实数据。'),
        ('技术架构', f'## 工程约束\n\n运行环境为 {a["platform"]}。已选择的规范为 {md(stack)}。\n\n{a["constraints"]}\n\n'
         '## 设计顺序\n\n从使用者操作追踪到业务规则、数据读写、可观察结果。优先复用仓库已有模块和测试入口。'
         '为每个 P0 任务确定可写路径、上下游边界与回退方式。未确认的外部服务、联网、持久化或收费依赖需先评估。'
         '\n\n## 首批实现单元\n\n' + '\n'.join(scheduled)),
        ('数据设计与存储决策', '## 数据需求评审\n\n' + grid('项目功能 | 场景 | 数据用途 | 业务限制 | 待核对', model)
         + '\n\n## 进入实现前\n\n只有明确需要持久化时才增加数据对象。核对主键、单位、精度、空值、索引、权限、'
         '保留期限、迁移及回退。记录采用的数据库版本和中文字段说明。无需存储的功能在工作文档写明原因。此处未执行 DDL。'),
        ('接口与调用契约', '## 按功能核对边界\n\n' + grid('项目功能 | 场景 | 目标输入与动作 | 可观察输出 | 调用方式', contracts)
         + '\n\n## 需要跨进程调用时\n\n以真实调用方和服务端为依据补充方法、路径、权限、请求响应样例、'
         '类型、单位、必填项、错误码、幂等及兼容计划。纯本地行为记录函数入口即可。未核实前不编造 URL 或部署服务。'),
        ('业务规则', f'## 适用范围\n\n{a["constraints"]}\n\n所有功能须以确认的验收描述为准。未决及互相冲突的'
         '规则单独登记，未经确认不得实施范围变化。商业模式只作待验证假设，不构成真实收费授权。\n\n'
         + '\n\n'.join(details)),
        ('开发任务拆解', '## 首版任务\n\n' + '\n'.join(scheduled) +
         '\n\n实际依赖、负责人、进度和证据以[任务看板](../../../../ai/TASK_BOARD.md)为准。'
         '保留前置启动任务的实际状态。后续候选功能如需开工，应形成新范围并获得确认。'),
        ('验收用例与回归计划', '## 逐项验证\n\n' + '\n\n'.join(tests)),
        ('需求与原型映射', '## 范围对应关系\n\n' + grid('原型编号 | 优先级 | 名称 | 需求 | 项目功能 | 任务 | 验收', mapping)
         + '\n\n具体实现路径由开发完成后填入[项目追踪矩阵](../../TRACEABILITY.md)。'
         '这份表仅证明编号关系，无法判断业务实现是否完整。')]
    files = {name: f'# {title}\n\n{note}\n\n{body}\n' for name, (title, body) in zip(DOCUMENTS, parts)}
    return files, work


def archive_version(rec, archived):
    """在索引内保留旧原件的绑定，历史恢复只复制原件，绝不复用批准。"""
    if archived.get('revision'):
        rec.setdefault('history', {})[str(archived['revision'])] = {
            k: archived[k] for k in ('plan', 'prototype')}


def historical(root, rec, n):
    require(type(n) is int and 0 < n <= rec.get('latest', rec['revision']), '目标历史版本不存在')
    prefix = slot(n)
    history = rec.get('history', {})
    require(isinstance(history, dict), '历史版本索引异常')
    stamp = history.get(str(n))
    if stamp is None:
        # 旧版本没有历史索引。必须能从独立的原始送审说明中核对两份原件。
        line = re.findall(r'^方案 SHA-256 为 `([a-f0-9]{64})`，原型 SHA-256 为 `([a-f0-9]{64})`。$',
                          get(root, prefix + '/REVIEW.md'), re.M)
        require(len(line) == 1, '旧版送审记录缺少唯一的原件摘要')
        stamp = dict(zip(('plan', 'prototype'), line[0]))
    require(isinstance(stamp, dict), '历史摘要异常')
    text = read_bound(root, prefix + '/plan.json', stamp['plan'])
    html = read_bound(root, prefix + '/prototype.html', stamp['prototype'], 6 * 1024 * 1024)
    p = parse_plan(text)
    match(p, html)
    return text, p, html


def compare_versions(active, previous, new, proposal, board):
    """仅列可证明的结构差异。HTML 内的语义变化和未登记依赖需要人工声明。"""
    old = {f['id']: f for f in previous['features']}
    fresh = {f['id']: f for f in proposal['features']}
    tasks = active['tasks']
    explicit = new.get('affected', [])
    require(isinstance(explicit, list) and all(isinstance(i, str) and i in tasks for i in explicit),
            '--affected 只能选生效版已登记的 P0 原型编号')
    changes = []
    for ref in sorted(old.keys() | fresh.keys()):
        if ref not in old:
            changes.append('新增 ' + ref + ' ' + fresh[ref]['priority'])
        elif ref not in fresh:
            changes.append('移出 ' + ref)
        elif old[ref] != fresh[ref]:
            fields = [key for key in ITEM if old[ref][key] != fresh[ref][key]]
            changes.append('调整 ' + ref + ' ' + ('、'.join(fields) or '扩展属性'))
    if not changes:
        changes.append('方案功能字段无差异')
    changed = [k for k in FIELDS if previous[k] != proposal[k]]
    if changed:
        changes.append('产品信息变化 ' + '、'.join(changed))
    if active['prototype'] != new['prototype']:
        changes.append('原型文件有变化，交互和隐含依赖需人工核对')
    else:
        changes.append('原型文件相同')
    if explicit:
        changes.append('人工指定影响 ' + '、'.join(explicit))
    rows = {r[0]: r for r in board}
    affected = {t for ref, t in tasks.items() if old[ref] != fresh.get(ref) or ref in explicit
                or rows[t][4] == '已取消' or 'platform' in changed or 'constraints' in changed}
    # 已登记的间接依赖也纳入核对，不静默把下游旧任务当成新需求的验证依据。
    while True:
        more = {r[0] for r in board if affected.intersection(r[3].split(','))} - affected
        if not more:
            break
        affected.update(more)
    affected.intersection_update(tasks.values())
    retained = sorted(set(tasks.values()) - affected)
    blocked = sorted(t for t in affected if rows[t][4] not in ('已完成', '已取消'))
    return dict(revision=new['revision'], status=new['status'], changes=changes, blocked=blocked,
                affected=sorted(affected), retained=retained)


def compare_pending(root, rec, plan):
    new = rec['pending']
    proposal = checked_version(root, new)
    return compare_versions(rec, plan, new, proposal, table(read(root, BOARD), HEAD))


def pending_view(root, rec, plan):
    if 'pending' not in rec:
        return {}
    try:
        return compare_pending(root, rec, plan)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        return dict(revision=rec['pending']['revision'], status='stale',
                    changes=['候选资料异常，请核对原件。当前生效版不变。'],
                    blocked=[], affected=[], retained=[])


def display_diff(view):
    print('独立候选 v%03d · %s' % (view['revision'], view['status']))
    for message in view['changes']:
        print('  ' + message)
    if view['status'] != 'stale':
        for key, title in (('retained', '沿用任务'), ('affected', '受影响任务'), ('blocked', '阻止切换的未结任务')):
            print('  ' + title, '、'.join(view[key]) or '无')


def prepare(root, rec, p, active=None, previous=None):
    """冲突检查与看板、追踪矩阵、工作文档生成一次性预演。"""
    config = load(root)
    before = {path: read(root, path) for path in (BOARD, REGISTER, TRACE)}
    board, reg, tr = [table(before[path], head) for path, head in
                      ((BOARD, HEAD), (REGISTER, REG), (TRACE, COLUMNS))]
    prior = set(rec.get('previous_tasks', []))
    unresolved = [r[0] for r in board if r[0] in prior and r[4] not in ('已完成', '已取消')]
    require(not unresolved, '先人工核对上一版未结任务并按规则处理，不能重复创建 ' + '、'.join(unresolved))
    require(prior <= {r[0] for r in board}, '上一版看板任务缺失，请先核对历史')
    start = max([3] + [int(row[0].split('-')[-1]) for row in board + reg])
    prefix = slot(rec['revision'])
    depends = ','.join(k for k in ('T-002', 'T-003') if any(r[0] == k and r[4] != '已取消' for r in board)) or '-'
    tasks, origins = {}, {}
    if active:
        view = compare_versions(active, previous, rec, p, board)
        display_diff(view)
        require(not view['blocked'], '不能切换。请在生效版继续处理受影响的未结任务，或撤回候选 ' +
                '、'.join(view['blocked']))
        for ref, t in active['tasks'].items():
            if t in view['retained']:
                tasks[ref] = t
                origins[ref] = active.get('origins', {}).get(ref, active['revision'])
        rec['origins'] = origins
    for f in p['features']:
        if f['priority'] != 'P0' or f['id'] in tasks:
            continue
        start += 1
        require(start <= 999999, '任务号超出支持范围')
        z = f'{start:03}'
        task = 'T-' + z
        tasks[f['id']] = task
        title = md(f['name'])
        board.append([task, 'P0', title, depends, '未开始', '-', 'QA-' + z, '-', f"产品第 {rec['revision']} 版 {f['id']}"])
        tr.append(['R-' + z, 'F-' + z, task, prefix + '/prototype.html', '-', '-', 'QA-' + z, '-', '已确认原型，待实现'])
        for code, path in feature_paths(task).items():
            reg.append([code, title, path])
    rec.update(tasks=tasks, status='ready')
    frozen, edits = design(p, rec, config)
    rec['documents'] = {k: digest(v) for k, v in frozen.items()}
    edits.update({prefix + '/' + k: value for k, value in frozen.items()})
    for ref in origins:
        for path in feature_paths(tasks[ref]).values():
            del edits[path]
    before.update(dict.fromkeys(edits))
    for path, header, data in [(BOARD, HEAD, board), (REGISTER, REG, reg), (TRACE, COLUMNS, tr)]:
        edits[path] = replace_grid(before[path], header, data)
    errors, warns, _ = validate(root, edits)
    require(not errors, '预演中止。' + '、'.join(errors))
    for warning in warns:
        print('提醒', warning)
    return edits, before


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--root', type=workspace, default=ROOT, help='协作根或旁挂业务根')
    group = parser.add_subparsers(dest='action')
    for action, title in [('status', '读取状态、审核版本及任务编号'), ('check', '复核原型与开发放行条件'),
                          ('diff', '核对独立候选和当前生效版的差异、任务影响与阻塞'),
                          ('withdraw', '撤回独立候选，保留生效版本、任务和历史资料'),
                          ('restore', '将历史方案和原型复制为新候选，重新审核'),
                          ('begin', '从想法进入需求阶段'), ('import', '登记新版本的 JSON 方案与 HTML 原型'),
                          ('approve', '按用户明确确认记录审核人和版本'), ('prepare', '根据已批准范围建立资料和任务')]:
        sub = group.add_parser(action, help=title, description=title, allow_abbrev=False)
        sub.add_argument('--root', type=workspace, default=argparse.SUPPRESS)
        if action in ('status', 'check', 'diff'):
            sub.add_argument('--json', action='store_true')
            continue
        sub.add_argument('--apply', action='store_true', help='写入。省略时仅预演')
        if action == 'begin':
            sub.add_argument('--idea', required=True)
        elif action == 'import':
            sub.add_argument('--plan', type=Path, required=True)
            sub.add_argument('--prototype', type=Path, required=True)
        else:
            sub.add_argument('--revision', type=int, required=True, help='当前审核版本号')
        if action in ('import', 'restore'):
            sub.add_argument('--affected', action='append', default=[], metavar='F-001',
                             help='额外声明受影响的生效版 P0 原型编号，可重复指定')
        if action == 'withdraw':
            sub.add_argument('--reason', required=True, help='原样保留候选资料，并另存撤回原因')
        if action == 'approve':
            sub.add_argument('--reviewer', required=True, help='确认原型的产品负责人')
            sub.add_argument('--confirm', required=True, choices=['确认原型'], help='仅在用户明确同意当前版本后使用')
    from product_prompts import PROMPTS, STAGES, standalone
    stage = group.add_parser('prompt', allow_abbrev=False, help='显示 Claude Code 与 Codex 共用的六阶段提示词')
    stage.add_argument('stage', choices=('list', *PROMPTS), help='list 列出阶段。' +
                       '，'.join(row['key'] + ' ' + row['nav'] for row in STAGES))
    export = group.add_parser('export', allow_abbrev=False, help='导出不含项目资料的通用产品经理工作台')
    export.add_argument('--output', type=Path, required=True, help='项目外尚未使用的 .html 文件路径')
    pair = group.add_parser('pair', allow_abbrev=False, help='只读检查正式审核方案，打印 HTML 配对和功能标记')
    pair.add_argument('--plan', required=True, type=Path, help='供正式送审使用的 UTF-8 JSON 方案')
    for sub in (stage, export, pair):
        sub.add_argument('--root', type=workspace, default=argparse.SUPPRESS, help='协作根，不提取项目资料')
    from design import add_commands, run_design
    add_commands(group)
    a = parser.parse_args()
    if a.action in ('progress', 'record', 'action'):
        return run_design(a)
    if a.action == 'prompt':
        if a.stage == 'list':
            for row in STAGES:
                print(row['key'], row['nav'])
        else:
            print(PROMPTS[a.stage])
        return 0
    if a.action == 'pair':
        _, plan = read_plan(a.plan)
        print(f'<meta name="ai-kit-plan" content="{pairing(plan)}">')
        for feature in plan['features']:
            print(f'data-feature="{feature["id"]}"')
        return 0
    if a.action == 'export':
        from dashboard import output_path
        path = output_path(a.output, a.root.resolve())
        html = standalone()
        with path.open('xb') as output:
            output.write(html)
        print('已导出六阶段 AI 产品经理，仅含通用提示词、示例和使用指南。', path)
        return 0
    root, action = a.root.resolve(), a.action or 'status'
    config = load(root)
    if action == 'diff':
        current, plan, _ = state(root)
        require('pending' in current, '当前没有独立候选版本，生效后导入新方案再查看差异')
        view = compare_pending(root, current, plan)
        if a.json:
            print(dump(dict(active=current['revision'], **view)))
        else:
            print('生效版 v%03d' % current['revision'])
            display_diff(view)
        return 0
    if action in ('status', 'check'):
        info = summary(root)
        key, n = info['status'], info['revision']
        if getattr(a, 'json', False):
            print(dump(info))
        else:
            print(f"产品审核 {key} · 版本 {n}　{info['message']}")
            if n:
                print('版本资料', slot(n))
            for feature, task in info['tasks'].items():
                print('原型', feature, '→ 项目任务', task)
            if info['pending']:
                display_diff(info['pending'])
            if key in ('invalid', 'stale'):
                try:
                    state(root)
                except (ValueError, KeyError, TypeError, OSError, RecursionError) as exc:
                    print('待核对', str(exc)[:300])
        return int(key in ('invalid', 'stale') or action == 'check' and key not in ('ready', 'inactive'))

    ensure_workspace(root)
    current, plan, raw = state(root, recover=action == 'import')
    status, n = current['status'], current['revision']
    previous = plan
    edits, before = {}, {}
    rec = {'format': 1, 'project': config['project']['code'], 'status': 'draft', 'revision': 0}
    if action == 'begin':
        require(status == 'inactive', '已有产品流程，请更新方案并按新版本导入')
        rec.update(idea=string(a.idea, '最初想法'), started=TODAY())
        print('已进入需求阶段。用 AI 产品经理复制阶段提示词，到 Claude Code 或 Codex 说明想法。如需正式送审，请按 scripts/AI产品经理.md 准备方案和原型，用 product pair 核对标记。')
    elif action == 'withdraw':
        target = current.get('pending')
        require(target and target['revision'] == a.revision, '请指定当前独立待审或已确认候选编号')
        reason = md(string(a.reason, '撤回原因', 1000))
        name = slot(a.revision) + '/WITHDRAWN.md'
        edits[name] = f"# 撤回第 {a.revision} 版候选\n\n{TODAY()}。{reason}\n\n第 {n} 版继续生效。原记录留存，不复用批准。\n"
        before[name] = None
        rec = current.copy()
        archive_version(rec, rec.pop('pending'))
        print('撤回候选', a.revision, '，继续使用生效版', n)
    elif action in ('import', 'restore'):
        require('pending' not in current, '已有独立候选。请先查看 product diff，切换或撤回后再导入')
        if action == 'restore':
            require(status == 'ready' and a.revision != n, '需要当前生效版以外的历史修订号')
            text, plan, html = historical(root, current, a.revision)
            rec['restored_from'] = a.revision
            print('从历史版本', a.revision, '另存待审稿，不恢复旧批准或变更代码')
        else:
            require(a.plan.suffix.lower() == '.json' and a.prototype.suffix.lower() == '.html', '需要 .json 方案和 .html 原型')
            text, plan = read_plan(a.plan)
            html = source(a.prototype.absolute(), 6 * 1024 * 1024)
            match(plan, html)
        require(not a.affected or status == 'ready', '仅生效版已有任务时可标注 --affected')
        n = current.get('latest', n) + 1
        require(n <= 999999, '已达到版本上限')
        prefix = slot(n)
        require(not safe(root, prefix).exists(), '版本目录已存在，请核对现有记录')
        if current.get('idea'):
            rec['idea'] = current['idea']
        rec.update(revision=n, imported=TODAY(), plan=digest(text), prototype=digest(html))
        if status == 'ready':
            rec['affected'] = sorted(set(a.affected))
            display_diff(compare_versions(current, previous, rec, plan, table(read(root, BOARD), HEAD)))
        else:
            rec['previous_tasks'] = current.get('previous_tasks', [])
            rec['history'] = current.get('history', {})
            archive_version(rec, current)
        for name, body in [('plan.json', text), ('prototype.html', html)]:
            edits[prefix + '/' + name] = body
        feedback = md(plan.get('feedback', '')) or '尚未记录补充意见。'
        history = '\n'.join('- ' + md(item) for item in plan.get('history', [])) or '暂无迭代记录。'
        edits[prefix + '/REVIEW.md'] = (
            f"# 第 {n} 版评审材料 · {md(plan['name'])}\n\n原始想法为 {md(rec.get('idea', plan['idea']))}\n\n"
            f"当前方案为 {md(plan['idea'])}\n\n[JSON 方案](plan.json) · [独立 HTML 原型](prototype.html)\n\n"
            f"方案 SHA-256 为 `{rec['plan']}`，原型 SHA-256 为 `{rec['prototype']}`。\n\n"
            f"## 本轮反馈\n\n{feedback}\n\n## 迭代摘要\n\n{history}\n\n"
            "请用户检查所有 P0 路径和验收条件。此页仅记录送审现场，最终依据为同目录的审批记录和当前产品索引。\n")
        before = dict.fromkeys(edits)
        if action == 'restore':
            edits[prefix + '/REVIEW.md'] += f'\n本次复制自第 {a.revision} 版，仍须重新确认原件和范围。\n'
        if rec.get('affected'):
            edits[prefix + '/REVIEW.md'] += '\n人工补充的影响范围为 ' + '、'.join(rec['affected']) + '。\n'
        if status == 'ready':
            rec = dict(current, pending=rec, latest=n)
            print('仅创建独立候选，当前生效版和任务继续可用。')
        print('送审版本', n, '· 功能数', len(plan['features']), '· 审查原型和首版范围后再确认。')
        printed = rec.get('pending', rec)
        print('方案 SHA-256', printed['plan'], '\n原型 SHA-256', printed['prototype'])
    else:
        active = current if 'pending' in current else None
        rec = (current['pending'] if active else current).copy()
        n, status = rec['revision'], rec['status']
        require(a.revision == n and n > 0, '版本号不符，请先核对当前产品版本')
        if active:
            plan = checked_version(root, rec)
        if action == 'approve':
            require(status == 'draft', '只有当前待审核的原型可以确认')
            reviewer = string(a.reviewer, '审核人', 80).strip()
            require(reviewer not in ('-', '未知', '待定', '未确认'), '请记录实际审核人或角色')
            approval = {k: rec[k] for k in ('revision', 'project', 'plan', 'prototype')}
            if active:
                display_diff(compare_pending(root, active, previous))
                approval['affected'] = rec['affected']
            approval.update(reviewer=reviewer, confirmed=True, time=TODAY())
            path = slot(n) + '/approval.json'
            edits[path] = dump(approval) + '\n'
            before[path] = None
            rec.update(status='approved', approval=digest(edits[path]))
            if active:
                rec = dict(active, pending=rec)
                print('候选已确认，生效版仍为', active['revision'], '。明确同意切换后再执行准备写入。')
            print('确认当前原型版本', n, '。接下来请预演 product prepare。')
        else:
            require(status == 'approved', '只能准备已明确确认且尚未生成资料的版本')
            if active:
                rec['history'] = active.get('history', {})
                archive_version(rec, active)
            edits, before = prepare(root, rec, plan, active, previous)
            for ref, number in rec['tasks'].items():
                print('首版任务', ref, '→', number)
    edits[INDEX] = dump(rec) + '\n'
    require(len(edits[INDEX].encode('utf-8')) <= 2 * 1024 * 1024, '索引过大，请先复核历史保存方式')
    before[INDEX] = raw
    for path in edits:
        if before[path] is None:
            require(not safe(root, path).exists(), '已有文件，禁止覆盖 ' + path)
        print(('新增 ' if before[path] is None else '更新 ') + path)
    if a.apply:
        if action in ('prepare', 'approve'):
            original, original_plan, _ = state(root)
            if 'pending' in original:
                compare_pending(root, original, original_plan)
        commit_files(root, edits, before)
        info = summary(root)
        require(info['status'] == rec['status'] and info['revision'] == rec['revision']
                and info['pending'].get('status') == rec.get('pending', {}).get('status'),
                '写后检查发现异常，请运行 product status 核对')
        print('已保存。' + info['message'])
    else:
        print('仅预演，没有写入。确认后追加 --apply。')


if __name__ == '__main__':
    entry(main)
