"""使用隔离项目校验登记、换机提示、面板与命令行对照，不调用外部 AI。"""
import json
import re
import unittest

import test_product as fixture


class DesignTests(unittest.TestCase):
    def setUp(self):
        c = fixture.ProductTests()
        c.setUp()
        self.addCleanup(c.doCleanups)
        self.fx = c
        self.root, self.cli, self.pm = c.project, c.run_cli, c.product
        self.proto = 'docs/03-prototype/chat-v001.html'
        self.save(self.proto, '<html>聊天原型 · 私有原件</html>')
        self.save('draft.md', '# 详细报告\n本地报告正文不进入快照')
        self.save('spec.md', '# 设计\n本地工作文档')
        self.index = self.root / 'ai/design.json'

    def save(self, name, text):
        (self.root / name).write_text(text, encoding='utf-8')

    def progress(self):
        return json.loads(self.pm('progress', '--json'))

    def record(self, stage, path, *opts, version='v001', **kwargs):
        return self.pm('record', stage, '--version', version, '--file', path, *opts, **kwargs)

    def model(self):
        page = self.fx.base / 'panel.html'
        self.cli('dashboard', '--output', str(page))
        raw = page.read_text(encoding='utf-8')
        page.unlink()
        self.assertNotIn('本地报告正文不进入快照', raw)
        self.assertNotIn('聊天原型 · 私有原件', raw)
        return json.loads(re.search(r'id="model">(.+?)</script>', raw)[1])

    def test_evidence_roundtrip_progress_and_reassessment(self):
        self.assertEqual(self.progress()['stages'][0]['state'], 'review')
        self.assertFalse(self.progress()['blocked'])
        self.record('create', self.proto)
        self.assertFalse(self.index.exists())
        self.record('create', self.proto, '--apply')
        # 所有系统都走一次真实 CRLF 输入，归档按协作约定写入 UTF-8/LF。
        source = self.root / 'draft.md'
        expected = '# 详细报告\n本地报告正文不进入快照'.encode('utf-8')
        windows = expected.replace(b'\n', b'\r\n')
        source.write_bytes(windows)
        self.record('gaps', 'draft.md', '--issues', '2', '--apply')
        p = self.progress()
        self.assertEqual((p['next'], p['blocked']), (2, True))
        self.assertIn('2 个问题', p['advice'])
        report = self.root / p['stages'][2]['evidence'][0]
        self.assertEqual(report.read_bytes(), expected)
        self.assertEqual(source.read_bytes(), windows)
        self.assertIn('尚未放行', self.cli('prompt', 'show', '03'))
        self.save('draft.md', '复检已解决，不覆盖旧报告')
        self.record('gaps', 'draft.md', '--issues', '0', '--apply')
        self.assertEqual(report.read_bytes(), expected)
        self.assertNotEqual(report.read_bytes(), source.read_bytes())
        self.assertEqual(self.progress()['next'], 3)
        self.record('docs', 'spec.md', '--apply', ok=False)
        self.record('docs', 'spec.md', '--confirm', '确认原型', '--apply')
        self.assertEqual(self.progress()['next'], 4)
        self.record('audit', 'draft.md', '--issues', '0', '--apply')
        p = self.progress()
        self.assertEqual((p['next'], p['blocked']), (5, False))
        self.assertNotEqual(p['stages'][5]['state'], 'done')
        self.assertEqual(self.model()['design'], p)
        self.save('spec.md', '增加了消息撤回')
        p = self.progress()
        self.assertEqual(p['stages'][4]['state'], 'changed')
        self.assertTrue(p['blocked'])
        self.record('audit', 'draft.md', '--issues', '0', '--apply', ok=False)
        self.assertIn('暂不开发', self.cli('context'))
        self.save(self.proto, '更改原件')
        self.assertEqual(self.progress()['stages'][0]['state'], 'changed')
        self.record('revise', self.proto, '--apply', version='v002', ok=False)
        self.save('second.html', '<html>第二版</html>')
        self.record('revise', 'second.html', '--apply', version='v002')
        p = self.progress()
        self.assertEqual(p['version'], 'v002')
        self.assertEqual(p['stages'][4]['state'], 'pending')
        self.assertEqual(p['stages'][1]['state'], 'done')

    def test_invalid_records_and_missing_report(self):
        for path in ('../plan.json', '../draft.md', 'draft.md', 'bad.html', '.git/private.html'):
            self.record('create', path, '--apply', ok=False)
        self.assertFalse(self.index.exists())
        self.record('create', self.proto, '--apply')
        self.record('gaps', 'draft.md', '--apply', ok=False)
        self.record('gaps', 'draft.md', '--issues', '-1', '--apply', ok=False)
        self.record('audit', 'draft.md', '--issues', '0', '--apply', ok=False)
        self.record('gaps', 'draft.md', '--issues', '1', '--apply')
        p = self.progress()
        report = self.root / p['stages'][2]['evidence'][0]
        report.write_text('归档被改写', encoding='utf-8')
        self.assertIn('归档报告', self.cli('doctor', ok=False))
        report.unlink()
        self.assertEqual(self.progress()['stages'][2]['state'], 'changed')
        self.index.write_text('{', encoding='utf-8')
        self.assertTrue(self.progress()['blocked'])
        self.index.unlink()
        self.assertTrue(self.progress()['blocked'])

    def test_formal_and_pending_are_separate(self):
        self.fx.ready()
        self.assertEqual(self.progress()['version'], 'v001')
        self.record('create', self.proto, '--apply', ok=False)
        self.record('audit', 'draft.md', '--issues', '0', '--apply')
        self.fx.p['features'][1]['priority'] = 'P0'
        self.fx.snapshot()
        printed = self.fx.send('--apply')
        pending = json.loads(self.fx.text('ai/product.json'))['pending']
        for key in ('plan', 'prototype'):
            self.assertIn(pending[key], printed)
        m = self.model()
        self.assertEqual(m['design']['version'], 'v001')
        self.assertFalse(m['design']['blocked'])
        self.assertEqual(m['product']['pending']['revision'], 2)
        self.assertIn('候选 v002', m['resume']['prompts']['continue'])
        self.fx.approve(2)
        self.pm('prepare', '--revision', '2', '--apply')
        self.assertEqual(self.progress()['stages'][4]['state'], 'pending')
        self.assertTrue(self.progress()['blocked'])
        self.assertIn('尚未放行', self.cli('prompt', 'show', '03'))
        self.record('audit', 'draft.md', '--issues', '0', '--apply', version='v002')
        self.save('docs/01-product/R-004.md', self.fx.text('docs/01-product/R-004.md') + '\n新增规则')
        self.assertEqual(self.progress()['stages'][4]['state'], 'changed')

    def test_restore_and_action_prompts_use_actual_project(self):
        for key, fragment in [('gaps', 'product record gaps'), ('audit', 'product record audit'),
                              ('fix', '不改业务代码'), ('check', '不要修改任何文件')]:
            self.assertIn(fragment, self.pm('action', key))
        self.cli('handoff', '--task', 'T-001', '--base', '本地', '--files', 'AGENTS.md',
                 '--summary', '对照初始化规则', '--next', '核对启动验收', '--check', '本地检查',
                 '--result', '缺少配置', '--verdict', '阻塞', '--apply')
        out = json.loads(self.cli('resume', '--json'))
        self.assertEqual(out['task'], 'T-001')
        self.assertEqual(out['last'], '对照初始化规则')
        self.assertEqual(out['next'], '核对启动验收')
        for mode, body in out['prompts'].items():
            self.assertEqual(self.cli('resume', '--mode', mode).strip(), body)
            self.assertIn('只读', body)
            self.assertIn('T-001', body)
            self.assertIn('核对启动验收', body)
        self.assertIn('--compare', out['prompts']['move'])
        self.assertIn('--expect 旧机提交号', out['prompts']['move'])
        self.assertIn('不能把新机自己的 HEAD 当成旧提交', out['prompts']['move'])
        self.assertEqual(self.model()['resume'], out)
        self.fx.send('--apply')
        self.assertIn('v001/REVIEW.md', self.cli('context'))
        self.assertIn('不修改项目', self.cli('resume', '--mode', 'continue'))
        self.assertFalse(self.index.exists())
