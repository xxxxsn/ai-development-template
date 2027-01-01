"""提示词正文、命令行、审批约束和离线面板数据边界。"""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import prompt_center as center

# 由 browser_dashboard.py 在隔离的浏览器配置内使用。同一份探针验证桌面和手机。
# 记录实际交给复制接口的内容，不触碰测试机的系统剪贴板。
BROWSER_PROBE = r"""
;(()=>{
  const find=s=>document.querySelector(s);
  const click=s=>{assertOK(find(s),'找不到 '+s);find(s).click()};
  const act=p=>click('[data-pc="'+p+'"]');
  const field=(s,v)=>{
    const el=find(s);assertOK(el,'缺少字段 '+s);
    el.value=v;
    el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true}));
  };
  const select=n=>click('.pcEntry[data-id="'+n+'"]');
  const content=()=>$('pcText').value;
  const snapshot=JSON.stringify(D);
  const descriptor=Object.getOwnPropertyDescriptor(navigator,'clipboard');
  let clipboard=[];
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:v=>clipboard.push(v)}});
  openPage('prompts');
  assertOK(document.querySelectorAll('.pcEntry').length===40,'40 个内置场景');
  if(innerWidth<=960)click('#pcFold');
  field('#pcQ','换电脑');
  assertOK(find('.pcEntry[data-id="10"]')&&find('.pcEntry[data-id="18"]'),'同义检索');
  field('#pcQ','');
  for(let n=1;n<=40;n++){
    select(n);
    const lengths=new Set();
    if([5,7,13,14,16,38].includes(n)){
      const before=clipboard.length;
      act('copy');
      assertOK(clipboard.length===before,'必填拦截 '+n);
      act('fillExample');
    }
    if(n===6)act('fillExample');
    for(const name of ['极简','标准','完整']){
      click('[data-mode="'+name+'"]');
      const text=content();
      assertOK(text.length>20&&!/待填写|undefined|【[^】]+】/.test(text),'占位符 '+n+name);
      if(n===17||n===18)assertOK(text.includes('未授权')&&!text.includes('我授权'),'默认预检 '+n);
      assertOK($('pcCopy').getAttribute('aria-disabled')==='false','可复制 '+n+' '+$('pcHint').textContent);
      act('copy');
      assertOK(clipboard[clipboard.length-1]===text,'复制正文 '+n+name);
      lengths.add(text);
    }
    assertOK(lengths.size===3,'三档内容有别 '+n);
    assertOK(document.documentElement.scrollWidth<=innerWidth+1,'场景溢出 '+n);
    act('source');
    assertOK($('pcDialog').open&&find('#pcDialog pre'),'场景原文 '+n);
    act('close');
  }
  assertOK(clipboard.length===120,'40 个场景的 120 次复制');
  select(17);click('#pcGrant');
  assertOK($('pcCopy').getAttribute('aria-disabled')==='true','授权缺少字段');
  field('[data-field="本次范围"]','docs/README.md');
  field('[data-field="私有仓库"]','https://example.org/owner/project.git');
  field('[data-field="目标分支"]','main');
  act('copy');
  assertOK($('pcDialog').open&&find('[data-pc="approve"]')&&clipboard.length===120,'二次核对');
  act('close');
  select(32);field('#pcTask','T-004');field('#pcTool','Codex');
  assertOK(content().includes('QA-004')&&content().includes('Codex'),'真实任务与工具');
  const initial=content();
  field('#pcText','手工修改');act('regen');
  assertOK(content()===initial,'重新生成');act('undo');
  assertOK(content()==='手工修改','恢复');
  click('#pcHeadStar button');click('[data-tab="收藏"]');
  assertOK(find('.pcEntry[data-id="32"]'),'收藏');
  click('#pcHeadStar button');
  act('create');field('#pcTitleInput','测试模板');field('#pcContent','核对 {{任务号}} 的 {{验收号}} 和 {{工具}}');
  act('save');assertOK(content().includes('核对 T-004 的 QA-004 和 Codex'),'变量替换');
  act('edit');field('#pcTitleInput','<b>测试文本</b>');act('save');
  assertOK(!find('.pcName h2 b'),'模板按文本呈现');
  act('delete');act('remove');
  assertOK(document.querySelectorAll('.pcEntry').length===40,'删除个人模板');
  assertOK(snapshot===JSON.stringify(D),'面板不得写入数据模型');
  if(descriptor)Object.defineProperty(navigator,'clipboard',descriptor);else delete navigator.clipboard;
  openPage('home');
})();
"""


class PromptCenterTests(unittest.TestCase):
    def command(self, *args, ok=True):
        p = subprocess.run([sys.executable, '-B', 'scripts/prompt_center.py', *args], cwd=ROOT,
                           text=True, encoding='utf-8', capture_output=True, timeout=30,
                           env=dict(os.environ, PYTHONUTF8='1'))
        self.assertEqual(p.returncode == 0, ok, p.stderr)
        self.assertNotIn('Traceback', p.stderr)
        return p.stdout

    def test_catalog_matches_all_markdown_and_placeholders(self):
        rows = center.catalog()
        self.assertEqual(list(range(1, 41)), [row['id'] for row in rows])
        self.assertEqual(40, len(set(r['title'] for r in rows)))
        index = (ROOT / 'prompts/README.md').read_text(encoding='utf-8')
        for row in rows:
            file = ROOT / row['path']
            self.assertIn('](' + file.name + ')', index)
            self.assertEqual(file.read_text(encoding='utf-8-sig'), row.get('raw'), file.name)
            self.assertIn(row['full'], row['raw'])
            self.assertIn(row['short'], row['raw'])
            self.assertGreaterEqual(len(row['steps']), 3)
            labels = {f[0] for f in row['fields']} | {'任务号'}
            self.assertFalse(set(re.findall('【([^】]+)】', row['full'] + row['short'])) - labels)

    def test_list_search_show_and_wrong_number(self):
        self.assertEqual(40, len(self.command('list').splitlines()))
        self.assertIn('跨电脑开发', self.command('list', '--query', '换电脑'))
        self.assertIn('新电脑首次克隆', self.command('list', '--query', '换电脑'))
        self.assertIn('跨模型交接', self.command('list', '--query', 'codex'))
        self.assertIn('按交接恢复', self.command('show', '03', '--short'))
        self.assertIn('重点复核', self.command('show', '32'))
        self.assertNotIn('我授权', self.command('show', '17'))
        for v in ('00', '41', '../1'):
            self.command('show', v, ok=False)

    def test_planning_authorization_and_invalid_state(self):
        for row in center.catalog():
            for status in ('draft', 'approved', 'stale', 'invalid', '未知'):
                text = center.show(row, status)
                if row['id'] in center.DESIGN:
                    self.assertIn('只做规划', text)
                    self.assertIn(row['full'], text)
                else:
                    self.assertIn('尚未放行', text)
                    self.assertNotIn(row['full'], text)
            if row['id'] in (17, 18):
                for status in ('ready', 'inactive'):
                    self.assertNotIn('我授权', center.show(row, status))
                    self.assertIn('本次无执行授权', center.show(row, status))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            side = root / '.ai-kit/ai'
            side.mkdir(parents=True)
            (side / 'TASK_BOARD.md').write_text('', encoding='utf-8')
            (side / 'product.json').write_text('invalid', encoding='utf-8')
            self.assertIn('尚未放行', self.command('show', '03', '--root', folder))
            self.assertIn('尚未放行', self.command('--root', folder, 'show', '17'))

    def test_embed_escape_and_custom_files_not_exported(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'scripts').mkdir()
            for path in ('scripts/prompt_catalog.json', 'scripts/prompt_center.html'):
                shutil.copyfile(ROOT / path, root / path)
            shutil.copytree(ROOT / 'prompts', root / 'prompts')
            row = center.catalog()[2]
            (root / row['path']).write_text('private-local-content', encoding='utf-8')
            f = root / 'scripts/prompt_catalog.json'
            data = json.loads(f.read_text(encoding='utf-8'))
            tag = '</script><script>alert(42)</script>'
            data[2]['desc'] = tag
            f.write_text(json.dumps(data), encoding='utf-8')
            with patch.object(center, 'ROOT', root):
                html = center.embed()
                self.assertNotIn('private-local-content', html)
                self.assertNotIn(tag, html)
                decoded = json.loads(re.search(r'id="pcLib">(.+?)</script>', html)[1])
                self.assertEqual(tag, decoded[2]['desc'])
                self.assertNotIn('raw', decoded[2])
                self.assertEqual(39, sum('full' in p for p in decoded))
                with self.assertRaises(ValueError):
                    center.show(decoded[2], 'inactive')
                data[4]['path'] = '../other.md'
                f.write_text(json.dumps(data), encoding='utf-8')
                with self.assertRaises(ValueError):
                    center.catalog()


if __name__ == '__main__':
    unittest.main()
