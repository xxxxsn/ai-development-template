"""在已安装 Chrome 的环境复现桌面及窄屏交互。仅打开本脚本新建的临时 HTML。"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = r"""
<script>
try {
  function assertOK(ok, label) { if (!ok) throw new Error(label) }
  assertOK(document.querySelectorAll('#nav a').length===16,'导航数量');
  assertOK((innerWidth<=760)===MOBILE_VIEW,'窗口宽度 ' + innerWidth);
  if(MOBILE_VIEW) {
    $('menu').click();
    assertOK($('side').classList.contains('open'),'展开导航');
  }
  for(const [id,name] of pages) {
    openPage(id);
    assertOK($('view').children.length && $('intro').querySelector('h1').innerText.trim(),name);
    assertOK(document.querySelector('nav a.on').hash==='#'+id,name+' 高亮');
    assertOK(document.documentElement.scrollWidth<=innerWidth+1, name+' 溢出 '+document.documentElement.scrollWidth);
    if ($('filter')) {
      $('filter').value='未命中的关键词';
      $('filter').dispatchEvent(new Event('input'));
      assertOK($('view').querySelector('.empty'),name+' 检索');
    }
  }
  openPage('home');
  document.querySelector('[data-status="未开始"]').click();
  assertOK(current==='tasks' && $('state').value==='未开始','进度跳转');
  $('state').value='全部';
  $('state').dispatchEvent(new Event('change'));
  $('filter').value='T-004';
  $('filter').dispatchEvent(new Event('input'));
  assertOK($('view').querySelectorAll('[data-task]').length===1,'筛选数量');
  $('view').querySelector('[data-task="T-004"]').click();
  assertOK($('detail').open && $('detailContent').innerText.includes('示例界面'),'任务详情');
  $('close').click();
  $('refresh').click();
  assertOK(!$('detail').open && !$('filter').value && $('view').querySelectorAll('[data-task]').length===4,'离线重置');
  /*PROMPT_PROBE*/
  /*PRODUCT_PROBE*/
  document.body.textContent='UI-PASS-16';
} catch(err) {
  document.body.textContent='UI-FAIL '+String(err);
}
</script>
</body>"""


def fixture(folder):
    app = folder / '测试'
    page = folder / '报告.html'

    def command(cwd, *args):
        subprocess.run([sys.executable, '-B', 'aikit.py', *args], cwd=cwd, check=True,
                       stdout=subprocess.DEVNULL, timeout=60)

    command(ROOT, 'init', '--target', str(app), '--profile', 'text-reader', '--apply')
    command(app, 'feature', '--id', '4', '--title', '示例界面', '--goal', '验证导航',
            '--accept', '可以检索', '--depends', '-', '--apply')
    command(app, 'dashboard', '--output', str(page))
    return page.read_text(encoding='utf-8')


def standalone_fixture(folder):
    output = folder / '通用产品经理.html'
    subprocess.run([sys.executable, '-B', 'aikit.py', 'product', 'export', '--output', str(output)],
                   cwd=folder / '测试', check=True, stdout=subprocess.DEVNULL, timeout=60)
    return output.read_text(encoding='utf-8')


def probe_page(browser, folder, document, checks, size, marker):
    # 不修改原始导出。将相同的产品经理探针注入两个副本，使用隔离配置。
    probe = folder / (marker + '.html')
    script = checks.replace('</script>', r'<\/script>').rsplit(r'<\/script>', 1)[0]
    page = document.rsplit('</body>', 1)[0] + script + '</script>\n</body></html>'
    probe.write_text(page, encoding='utf-8')
    profile = folder / (marker + '-' + size.replace(',', '-'))
    result = subprocess.run([browser, '--headless', '--disable-gpu', '--disable-background-networking',
                             '--no-first-run', '--user-data-dir=' + str(profile),
                             '--window-size=' + size, '--dump-dom', probe.as_uri()],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=60)
    if result.returncode or not re.search(r'<body[^>]*>' + marker + r'\s*</body>', result.stdout):
        raise SystemExit(size + ' ' + marker + ' 交互检查失败 ' + result.stdout[-300:] + result.stderr[-500:])


def review_fixture(document, draft):
    """只修改测试页数据，分别检查正式待审和设计阻塞，不操作真实审核。"""
    holder = re.search(r'<script type="application/json" id="model">(.+?)</script>', document)
    data = json.loads(holder[1])
    data['design'].update(active=True, next=4, blocked=not draft, issues=['尚有一个待核对项'])
    data['design']['stages'][4].update(state='blocked', label='待处理', evidence=['docs/核对.md'])
    data['product'].update(status='draft' if draft else 'ready', revision=1, pending={} if draft else
                           dict(revision=2, status='draft', changes=['差异文本 <em>演示</em>'],
                                affected=['T-004'], retained=['T-005'], blocked=['T-004']))
    safe = json.dumps(data, ensure_ascii=False).replace('<', r'\u003c')
    return document[:holder.start(1)] + safe + document[holder.end(1):]


REVIEW = """
<script>
try{
 const ensure=(yes,key)=>{if(!yes)throw Error(key)};
 const find=s=>document.querySelector(s),hit=s=>find(s).click();
 const writes=[];
 Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:v=>writes.push(v)}});
 openPage('product');
 ensure(find('#pmStages [aria-current]').dataset.n==='4','推荐核对');
 hit('#pmFix');ensure(writes.pop()===D.productActions.fix,'修正提示词');
 hit('#pmEvidence');ensure(find('#pmDb').textContent.includes('docs/核对.md'),'证据路径');hit('#pmClose');
 if(D.product.pending.revision){
  hit('#pmDiff');
  ensure(!find('#pmDb em')&&find('#pmDb').textContent.includes('T-004')&&find('#pmDb').textContent.includes('T-005'),'版本影响与转义');
  hit('#pmClose');
 }
 hit('#pmStages [data-n="5"]');
 ensure(find('#pmCopy').textContent.includes('开工前检查'),'未放行时检查');
 hit('#pmCopy');hit('#pmPreview');
 ensure(find('#pmFull').textContent===D.productActions.check,'未放行时预览');
 hit('#pmDf [data-copy]');hit('#pmClose');hit('#pmAll');hit('#pmDb [data-copy="5"]');
 hit('#pmDb [data-read="5"]');hit('#pmDf [data-copy]');
 ensure(writes.length===4&&writes.every(v=>v===D.productActions.check&&v!==D.productPrompts.develop),'所有入口仅复制开工检查');
 hit('#pmClose');openPage('prompts');
 ensure(find('#view .pcSafety').textContent.includes(D.product.status==='draft'?'产品审核':'设计检查'),'两个页面的阻塞原因一致');
 document.body.textContent='UI-PASS-REVIEW';
}catch(err){document.body.textContent='UI-FAIL '+String(err)}
</script>"""


def main():
    browser = next((p for b in ('google-chrome', 'chromium', 'chromium-browser')
                    if (p := shutil.which(b))), None)
    if not browser:
        raise SystemExit('本项测试需要安装 Chrome 或 Chromium')
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory).resolve()
        document = fixture(folder)
        standalone = standalone_fixture(folder)
        from test_prompt_center import BROWSER_PROBE
        pm = (ROOT / 'tests/browser_product.js').read_text(encoding='utf-8')
        independent = """
<script>
try {
  /*PRODUCT_PROBE*/
  document.body.textContent='UI-PASS-PM';
} catch(err) {
  document.body.textContent='UI-FAIL '+String(err);
}
</script>
</body>""".replace('/*PRODUCT_PROBE*/', pm)
        for size, mobile in [('1440,900', 'false'), ('390,844', 'true')]:
            checks = PROBE.replace('MOBILE_VIEW', mobile).replace('/*PROMPT_PROBE*/', BROWSER_PROBE)
            checks = checks.replace('/*PRODUCT_PROBE*/', pm)
            probe_page(browser, folder, document, checks, size, 'UI-PASS-16')
            probe_page(browser, folder, standalone, independent, size, 'UI-PASS-PM')
            # 两个视口分别检查两种阻塞来源。
            probe_page(browser, folder, review_fixture(document, mobile == 'true'), REVIEW, size, 'UI-PASS-REVIEW')
            print(size, '恢复现场、设计证据、保存报告、审核限制、16 个分区、六阶段通用提示词、30 条示例、独立导出、40 个场景、导航、检索、筛选、详情、离线重置与宽度检查通过')


if __name__ == '__main__':
    main()
