"""在已安装 Chrome 的环境复现桌面及窄屏交互。仅打开本脚本新建的临时 HTML。"""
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
            print(size, '16 个分区、六阶段通用提示词、30 条示例、独立导出、40 个场景、导航、检索、筛选、详情、离线重置与宽度检查通过')


if __name__ == '__main__':
    main()
