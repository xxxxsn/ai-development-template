"""从真实日常入口验证六阶段通用工作台、资料隔离和独立正式审核。"""
import json
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from product import compare_versions, pairing, DOCUMENTS
from product_prompts import PROMPTS, STAGES, EXAMPLES, payload, script_json


class ProductTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / '新项目'
        self.cli = ROOT / 'aikit.py'
        self.run_cli('init', '--name', '需求工作台', '--code', 'my-tool', '--description',
                     '先评审原型，再开发。', '--target', self.project, '--apply')
        self.cli = self.project / 'aikit.py'
        self.p = dict(format='ai-kit-product/1', name='需求工作台', idea='让用户少记提示词🌱',
                      audience='个人用户', pain='常忘记操作顺序', value='一次找到流程', business='免费试用',
                      platform='桌面网页', constraints='不上传原始文件', competition='人工记录，待访谈',
                      history=['从简化输入开始'], reviewed=True, features=[
                          dict(id='F-001', name='查询 | 记录', priority='P0', description='按场景选择\n输入', acceptance='找到三个结果'),
                          dict(id='F-002', name='导出', priority='P1', description='导出结果', acceptance='本地文件可读'),
                          dict(id='F-003', name='收藏', priority='P0', description='选中星标', acceptance='重复操作取消收藏')])
        self.plan, self.proto = self.base / 'plan.json', self.base / 'ui.html'
        self.snapshot()

    def run_cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, '-B', self.cli, *args], cwd=self.base, capture_output=True,
                           text=True, encoding='utf-8', env=dict(os.environ, PYTHONUTF8='1'), timeout=60)
        text = p.stdout + p.stderr
        self.assertNotIn('Traceback', text)
        self.assertEqual(p.returncode == 0, ok, text[-1100:])
        return text

    def test_stage_prompts_identical_to_snapshot_do_not_copy_private_data_or_approve(self):
        self.product('begin', '--idea', '只在磁盘留存的测试想法', '--apply')
        before = {p: p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        output = self.base / '产品经理快照.html'
        self.run_cli('dashboard', '--output', output)
        payload = json.loads(re.search(r'id="model">(.+?)</script>', output.read_text(encoding='utf-8'))[1])
        self.assertEqual(payload['product']['status'], 'draft')
        self.assertEqual(payload['productPrompts'], PROMPTS)
        self.assertEqual(tuple(PROMPTS), ('create', 'revise', 'gaps', 'docs', 'audit', 'develop'))
        self.assertEqual(payload['productStages'], STAGES)
        self.assertEqual(payload['productExamples'], EXAMPLES)
        self.assertGreater(len(PROMPTS['docs']), 550, '覆盖普通项目摘要截断边界')
        for stage in PROMPTS:
            text = self.product('prompt', stage).rstrip()
            self.assertEqual(text, payload['productPrompts'][stage])
            for private in ('只在磁盘留存的测试想法', self.p['name'], '股智控', str(self.project)):
                self.assertNotIn(private, text)
            for word in ('AGENTS.md', 'CLAUDE.md', '不把它们或复制提示词的动作视为用户确认', '推送'):
                self.assertIn(word, text)
            if stage != 'develop':
                self.assertIn('不编写业务代码', text)
            for word in ('核对工作目录', '遵守已有审批流程'):
                self.assertIn(word, text)
        self.assertEqual(before, {p: p.read_bytes() for p in self.project.rglob('*') if p.is_file()})

    def test_stage_specific_contracts_and_prompt_errors(self):
        for stage, words in {
                'create': ('当前对话', '第一份交付物', '独立的 HTML', '模拟数据', '离线可用',
                           '没有图形界面', '不预设行业', '推迟'),
                'revise': ('原件', '递增版本号', '保留旧版', '回归', '旧版确认不能自动沿用'),
                'gaps': ('只评审', '影响核心流程', '触发步骤', '需要真实系统才能验证'),
                'docs': ('核实我的确认', '暂停', '相对路径', '接口', '字段', '验收', '交接',
                         '不适用', '不要把写完文档当作测试或开发已经完成'),
                'audit': ('只读核对', '反查', '不适用', '阻止', '复查', '不更改文件'),
                'develop': ('不构成开工授权', '本轮任务范围', '暂停', '回归', '不擅自', '交接', '验收'),
        }.items():
            for word in words:
                self.assertIn(word, PROMPTS[stage])
        self.product('prompt', ok=False)
        self.product('prompt', 'approve', ok=False)
        self.product('prompt', 'docs', '--apply', ok=False)
        self.assertFalse((self.project / 'ai/product.json').exists())
        self.assertEqual(self.status(), 'inactive')

    def test_six_stages_and_thirty_examples_are_independent(self):
        self.assertEqual(self.product('prompt', 'list').splitlines(),
                         ['create 生成原型', 'revise 修改原型', 'gaps 检查遗漏',
                          'docs 生成开发文档', 'audit 核对一致性', 'develop 开始开发'])
        self.assertEqual([s['key'] for s in STAGES], list(PROMPTS))
        self.assertEqual(len(set(PROMPTS.values())), 6)
        self.assertEqual([row[0] for row in EXAMPLES],
                         ['聊天软件', '门店预约', '企业审批', '桌面软件', '命令行工具'])
        self.assertTrue(all(len(row[2]) == 6 for row in EXAMPLES))
        sentences = {line for row in EXAMPLES for line in row[2]}
        self.assertEqual(len(sentences), 30)
        for i, row in enumerate(STAGES):
            self.assertTrue(all(isinstance(j, int) and 0 <= j < 6 and i != j for j in row['next']))
            text = PROMPTS[row['key']]
            self.assertNotRegex(text, '股智控|群聊|理发师|报销单|照片按月|v002|Spring Boot|MySQL')
            self.assertFalse(any(s in text for s in sentences))
        raw = {'sample': '</script><script>throw 1</script>&'}
        self.assertNotIn('<', script_json(raw))
        self.assertEqual(json.loads(script_json(raw)), raw)

    def test_standalone_export_no_project_and_no_overwrite(self):
        self.send('--apply')
        files = lambda: {p: p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
        before = files()
        page = self.base / '通用 产品经理.html'
        self.product('export', '--output', page)
        body = page.read_text(encoding='utf-8')
        packed = json.loads(re.search(r'id="pmModel">(.+?)</script>', body)[1])
        self.assertEqual(packed, payload())
        for private in ('neverEmbedPrivatePrototype', self.p['name'], self.p['idea'], str(self.base),
                        'id="model"', '旧版工作区', 'product-workspace.json', '股智控'):
            self.assertNotIn(private, body)
        self.assertIn("connect-src 'none'", body)
        self.assertNotRegex(body, r'<script[^>]*\bsrc=|<link[^>]*\bhref=')
        for out in (page, self.project / 'out.html', self.base / 'bad.md', self.base / 'missing/file.html'):
            self.product('export', '--output', out, ok=False)
        self.assertEqual(page.read_text(encoding='utf-8'), body)
        self.assertEqual(files(), before)
        self.product('export', '--apply', '--output', self.base / 'no.html', ok=False)
        # 同一发行版从母版导出应逐字节相同，包括项目已送审的情形。
        other = self.base / '母版.html'
        self.cli = ROOT / 'aikit.py'
        self.product('export', '--output', other)
        self.assertEqual(other.read_bytes(), page.read_bytes())

    def test_pair_is_read_only_and_import_uses_same_markers(self):
        before = self.plan.read_bytes()
        marks = self.product('pair', '--plan', self.plan).splitlines()
        self.assertEqual(marks, [f'<meta name="ai-kit-plan" content="{pairing(self.p)}">',
                                 'data-feature="F-001"', 'data-feature="F-002"', 'data-feature="F-003"'])
        self.assertEqual(before, self.plan.read_bytes())
        self.assertEqual(self.status(), 'inactive')
        self.proto.write_text(marks[0] + ''.join('<p ' + x + '>试用</p>' for x in marks[1:]), encoding='utf-8')
        self.send()
        self.product('pair', '--plan', self.proto, ok=False)
        self.product('pair', '--plan', self.plan, '--apply', ok=False)
        self.p['features'][0]['acceptance'] += '再次尝试'
        self.plan.write_text(json.dumps(self.p), encoding='utf-8')
        self.assertNotEqual(self.product('pair', '--plan', self.plan).splitlines()[0], marks[0])
        self.send(ok=False)
        self.plan.write_text('{"name":"无效方案"}', encoding='utf-8')
        self.product('pair', '--plan', self.plan, ok=False)
        self.assertFalse((self.project / 'ai/product.json').exists())

    def snapshot(self):
        self.plan.write_text(json.dumps(self.p, ensure_ascii=False), encoding='utf-8')
        self.proto.write_text('<!doctype html><meta name="ai-kit-plan" content="' + pairing(self.p) + '">'
                              + ''.join(f'<button data-feature="{f["id"]}">查看</button>' for f in self.p['features'])
                              + '<script>window.neverEmbedPrivatePrototype=1</script>', encoding='utf-8')

    def product(self, *args, **kw):
        return self.run_cli('product', *args, **kw)

    def send(self, *opts, **kw):
        return self.product('import', '--plan', self.plan, '--prototype', self.proto, *opts, **kw)

    def approve(self, n=1, **kw):
        return self.product('approve', '--revision', str(n), '--reviewer', '负责人',
                            '--confirm', '确认原型', '--apply', **kw)

    def ready(self):
        self.send('--apply')
        self.approve()
        self.product('prepare', '--revision', '1', '--apply')

    def text(self, name):
        return (self.project / name).read_text(encoding='utf-8')

    def status(self, ok=True):
        return json.loads(self.product('status', '--json', ok=ok))['status']

    def test_full_path_no_implicit_approval(self):
        self.assertEqual(self.status(), 'inactive')
        self.product('check')
        self.product('begin', '--idea', '只知道想做个应用')
        self.assertFalse((self.project / 'ai/product.json').exists())
        self.product('begin', '--idea', '只知道想做个应用', '--apply')
        self.assertIn('暂不开发', self.run_cli('start'))
        self.send()
        self.assertFalse((self.project / 'docs/00-project/product').exists())
        self.send('--apply')
        self.assertEqual(self.status(), 'draft')
        self.product('check', ok=False)
        self.product('prepare', '--revision', '1', '--apply', ok=False)
        self.product('approve', '--revision', '1', '--reviewer', '甲', '--apply', ok=False)
        self.approve(2, ok=False)
        self.approve()
        self.assertEqual(self.status(), 'approved')
        self.product('check', ok=False)
        self.approve(ok=False)
        self.product('prepare', '--revision', '1')
        self.assertNotIn('T-004', self.text('ai/TASK_BOARD.md'))
        self.product('prepare', '--revision', '1', '--apply')
        self.assertEqual(self.status(), 'ready')
        self.product('check')
        self.run_cli('check')
        self.assertIn('TRACE.md', self.run_cli('context', '--level', 'core', '--limit', '1000'))
        for name in DOCUMENTS:
            self.assertIn('需求工作台', self.text('docs/00-project/product/v001/' + name))
        self.assertIn('F-002 | P1', self.text('docs/00-project/product/v001/TRACE.md'))
        board = self.text('ai/TASK_BOARD.md')
        self.assertIn('T-005', board)
        self.assertNotIn('T-006', board)
        self.assertNotIn('已完成', board)
        self.assertIn('QA-004', self.run_cli('trace', 'T-004'))
        self.product('prepare', '--revision', '1', '--apply', ok=False)
        self.assertEqual(board, self.text('ai/TASK_BOARD.md'))

    def test_guard_applies_to_task_team_feature_and_verify(self):
        self.send('--apply')
        self.assertIn('暂不开发', self.run_cli('task', 'T-001', '--state', '进行中',
                                           '--owner', '甲', '--next', '开工', '--apply', ok=False))
        self.assertIn('暂不开发', self.run_cli('feature', '--id', '4', '--title', '开发',
                                           '--goal', '检查', '--accept', '通过', '--apply', ok=False))
        self.assertIn('暂不开发', self.run_cli('team', 'claim', 'T-001', '--scope', 'src', '--owner', '甲',
                                           '--next', '写测试', '--apply', ok=False))
        self.assertIn('暂不开发', self.run_cli('verify', '--task', 'T-001', '--run', '--',
                                           sys.executable, '-c', 'print(123)', ok=False))
        self.assertIn('尚未放行', self.run_cli('prompt', 'show', '03'))
        self.assertNotIn('进行中', self.text('ai/TASK_BOARD.md'))

    def test_preview_mismatch_and_malformed_input(self):
        self.p['idea'] += '更新'
        self.plan.write_text(json.dumps(self.p), encoding='utf-8')
        self.send('--apply', ok=False)
        self.snapshot()
        self.proto.write_text(self.proto.read_text(encoding='utf-8').replace('F-003', 'F-004'), encoding='utf-8')
        self.send('--apply', ok=False)
        for change in (dict(features=[]), dict(features=[self.p['features'][1]]),
                       dict(features=[self.p['features'][0]] * 2), dict(history='错误'), dict(name='')):
            self.plan.write_text(json.dumps(self.p | change), encoding='utf-8')
            self.send('--apply', ok=False)
        self.assertEqual(self.status(), 'inactive')

    def test_revision_and_tamper_detection(self):
        self.send('--apply')
        self.approve()
        self.p['feedback'] = '保留一条记录'
        self.snapshot()
        self.send('--apply')
        self.assertEqual(self.status(), 'draft')
        self.approve(1, ok=False)
        self.approve(2)
        self.product('prepare', '--revision', '2', '--apply')
        self.assertTrue((self.project / 'docs/00-project/product/v001/approval.json').is_file())
        for name in ('prototype.html', 'plan.json', 'approval.json', 'API.md', 'TRACE.md'):
            path = self.project / 'docs/00-project/product/v002' / name
            raw = path.read_bytes()
            path.write_bytes(raw + b' ')
            self.assertEqual(self.status(False), 'stale')
            self.run_cli('check', ok=False)
            path.write_bytes(raw)
        self.product('check')
        index = self.project / 'ai/product.json'
        index.unlink()
        self.assertEqual(self.status(False), 'invalid')

    def test_indirect_impact_and_explicit_changes(self):
        active = dict(tasks={'F-001': 'T-004', 'F-003': 'T-005'}, prototype='a')
        board = [['T-004', '', '', '-', '已完成'], ['T-005', '', '', 'T-009', '未开始'],
                 ['T-009', '', '', 'T-004', '已完成']]
        draft = dict(prototype='b', revision=2, status='draft')
        requested = compare_versions(active, self.p, dict(draft, affected=['F-001']), self.p, board)
        self.assertEqual(requested['affected'], ['T-004', 'T-005'])
        self.assertEqual(requested['blocked'], ['T-005'])
        self.assertEqual(requested['retained'], [])
        for field in ('platform', 'constraints'):
            proposal = dict(self.p, **{field: '已更改'})
            self.assertEqual(compare_versions(active, self.p, draft, proposal, board)['blocked'], ['T-005'])

    def test_candidate_impact_cannot_suspend_existing_work(self):
        self.ready()
        board = self.project / 'ai/TASK_BOARD.md'
        # 这里用没有启动依赖的测试任务，模拟已在进行的业务功能。
        board.write_text(self.text('ai/TASK_BOARD.md').replace('T-002,T-003', '-'), encoding='utf-8')
        self.run_cli('task', 'T-004', '--state', '进行中', '--owner', '甲', '--next', '处理查询', '--apply')
        self.p['features'][0]['acceptance'] += '支持按名称搜索'
        self.snapshot()
        preview = self.send()
        self.assertIn('阻止切换的未结任务 T-004', preview)
        self.assertNotIn('pending', self.text('ai/product.json'))
        self.send('--apply')
        self.send('--apply', ok=False)
        info = json.loads(self.product('status', '--json'))
        self.assertEqual((info['revision'], info['status']), (1, 'ready'))
        self.assertEqual((info['pending']['revision'], info['pending']['status']), (2, 'draft'))
        diff = json.loads(self.product('diff', '--json'))
        self.assertEqual(diff['affected'], ['T-004'])
        self.assertEqual(diff['retained'], ['T-005'])
        self.assertNotIn('支持按名称搜索', json.dumps(diff, ensure_ascii=False))
        self.approve(2)
        self.assertEqual(json.loads(self.product('status', '--json'))['pending']['status'], 'approved')
        before = self.text('ai/product.json')
        for flags in ((), ('--apply',)):
            self.assertIn('不能切换', self.product('prepare', '--revision', '2', *flags, ok=False))
        self.assertEqual(before, self.text('ai/product.json'))
        self.assertFalse((self.project / 'docs/00-project/product/v002/TASKS.md').exists())
        # 候选获批不改变旧版审批、任务流转与验收资格。
        self.run_cli('task', 'T-004', '--state', '待验收', '--next', '测试原范围', '--apply')
        self.product('prepare', '--revision', '2', '--apply', ok=False)
        args = ('withdraw', '--revision', '2', '--reason', '本轮只做原范围')
        self.product(*args)
        self.assertEqual(before, self.text('ai/product.json'))
        self.product(*args, '--apply')
        self.assertIn('本轮只做原范围', self.text('docs/00-project/product/v002/WITHDRAWN.md'))
        self.assertTrue((self.project / 'docs/00-project/product/v002/approval.json').exists())
        self.assertEqual(json.loads(self.product('status', '--json'))['pending'], {})
        self.product('prepare', '--revision', '2', '--apply', ok=False)
        self.product('restore', '--revision', '2', '--apply')
        self.assertEqual(json.loads(self.product('diff', '--json'))['revision'], 3)
        self.product('prepare', '--revision', '3', '--apply', ok=False)
        self.assertFalse((self.project / 'docs/00-project/product/v003/approval.json').exists())

    def test_reuse_preserves_working_copy_and_original_trace(self):
        self.ready()
        self.p['features'][1]['priority'] = 'P0'
        self.snapshot()
        path = self.project / 'docs/02-features/F-004.md'
        path.write_text(self.text('docs/02-features/F-004.md') + '\n人工补充内容\n', encoding='utf-8')
        work = path.read_bytes()
        old = self.text('docs/00-project/TRACEABILITY.md')
        self.send('--apply')
        self.approve(2)
        self.product('prepare', '--revision', '2', '--apply')
        self.assertEqual(path.read_bytes(), work)
        info = json.loads(self.product('status', '--json'))
        self.assertEqual((info['revision'], info['status'], info['pending']), (2, 'ready', {}))
        self.assertEqual(info['tasks'], {'F-001': 'T-004', 'F-002': 'T-006', 'F-003': 'T-005'})
        trace = self.text('docs/00-project/TRACEABILITY.md')
        for row in old.splitlines():
            if 'T-004' in row or 'T-005' in row:
                self.assertIn(row, trace)
        self.assertIn('v002/prototype.html', trace)
        self.product('restore', '--revision', '1', '--apply')
        self.assertIn('调整 F-002 priority', self.product('diff'))
        self.assertEqual(json.loads(self.product('diff', '--json'))['blocked'], ['T-006'])
        self.approve(3)
        self.run_cli('task', 'T-006', '--state', '已取消', '--note', '测试中确认撤回导出需求',
                     '--next', '检查候选', '--apply')
        self.product('prepare', '--revision', '3', '--apply')
        self.product('check')
        self.run_cli('check')
        self.assertEqual(json.loads(self.product('status', '--json'))['tasks'],
                         {'F-001': 'T-004', 'F-003': 'T-005'})
        self.assertEqual(path.read_bytes(), work)
        old_proto = self.project / 'docs/00-project/product/v001/prototype.html'
        old_proto.write_bytes(old_proto.read_bytes() + b' ')
        self.assertEqual(self.status(False), 'stale')

    def test_pending_scope_and_damage_are_isolated(self):
        self.ready()
        self.send('--affected', 'F-002', '--apply', ok=False)
        self.assertIn('方案功能字段无差异', self.send())
        self.send('--affected', 'F-001', '--apply')
        self.assertEqual(json.loads(self.product('diff', '--json'))['blocked'], ['T-004'])
        damaged = self.project / 'docs/00-project/product/v002/prototype.html'
        damaged.write_bytes(damaged.read_bytes() + b' ')
        self.approve(2, ok=False)
        self.product('diff', ok=False)
        info = json.loads(self.product('status', '--json'))
        self.assertEqual((info['status'], info['pending']['status']), ('ready', 'stale'))
        self.product('withdraw', '--revision', '1', '--reason', '编号不对', '--apply', ok=False)
        self.product('withdraw', '--revision', '2', '--reason', '材料损坏', '--apply')
        self.product('restore', '--revision', '2', '--apply', ok=False)
        self.assertEqual(self.status(), 'ready')

    def test_original_files_preserved_and_conflict_atomic(self):
        self.run_cli('feature', '--id', '19', '--title', '旧业务', '--goal', '原有', '--accept', '保留', '--apply')
        self.send('--apply')
        self.approve()
        before = self.text('ai/TASK_BOARD.md')
        path = self.project / 'docs/10-testing/QA-021.md'
        path.write_text('原有内容', encoding='utf-8')
        self.product('prepare', '--revision', '1', '--apply', ok=False)
        self.assertEqual(self.text('ai/TASK_BOARD.md'), before)
        self.assertEqual(path.read_text(encoding='utf-8'), '原有内容')
        self.assertFalse((self.project / 'docs/02-features/F-020.md').exists())
        path.unlink()
        self.product('prepare', '--revision', '1', '--apply')
        self.assertIn('T-020', self.text('ai/TASK_BOARD.md'))
        self.assertIn('旧业务', self.text('ai/TASK_BOARD.md'))

    def test_dashboard_never_embeds_imported_program_or_idea(self):
        self.ready()
        output = self.base / 'dash.html'
        self.run_cli('dashboard', '--output', output)
        body = output.read_text(encoding='utf-8')
        self.assertNotIn('neverEmbedPrivatePrototype', body)
        self.assertNotIn('让用户少记提示词', body)
        self.assertIn('"status": "ready"', body)
        self.assertIn('AI 产品经理', body)
        self.assertIn('AI 提示词中心', body)

    def test_board_drift_blocks_opening_and_bad_index_fails_closed(self):
        self.ready()
        path = self.project / 'docs/00-project/TRACEABILITY.md'
        path.write_text(path.read_text(encoding='utf-8').replace('T-004', 'T-099'), encoding='utf-8')
        self.assertEqual(self.status(False), 'stale')
        path = self.project / 'ai/product.json'
        path.write_text('{"status": "ready", "status": "draft"}', encoding='utf-8')
        self.assertEqual(self.status(False), 'invalid')
        self.product('check', ok=False)
        self.send('--apply', ok=False)

    def test_mother_and_sidecar(self):
        self.cli = ROOT / 'aikit.py'
        self.product('begin', '--idea', '不能写进发行母版', '--apply', ok=False)
        legacy = self.base / 'old-project'
        legacy.mkdir()
        (legacy / 'README.md').write_text('业务说明', encoding='utf-8')
        self.run_cli('init', '--target', legacy, '--mode', 'sidecar', '--profile', 'text-reader', '--apply')
        self.cli = legacy / '.ai-kit/aikit.py'
        self.product('export', '--output', legacy / '禁止.html', ok=False)
        self.assertIn('gaps 检查遗漏', self.product('prompt', 'list', '--root', legacy))
        self.send('--root', legacy, '--apply')
        self.approve()
        self.product('--root', legacy, 'prepare', '--revision', '1', '--apply')
        self.product('check')
        self.assertEqual((legacy / 'README.md').read_text(encoding='utf-8'), '业务说明')
        self.assertTrue((legacy / '.ai-kit/ai/product.json').is_file())


if __name__ == '__main__':
    unittest.main()
