// 随 tests/browser_dashboard.py 在新建离线工作区执行。拦截下载，验证两种文件的确切内容。
(()=>{
 'use strict';
 const check=(value,label)=>{if(!value)throw new Error('产品经理 · '+label)};
 const find=s=>document.querySelector(s);
 function click(s){const el=find(s);check(el,'未找到 '+s);el.click()}
 const act=action=>click('[data-pm="'+action+'"]');
 const stage=n=>check(find('#pmRoot [aria-current="step"]').dataset.index===String(n)&&document.documentElement.scrollWidth<=innerWidth+1,'步骤与宽度 '+n);
 const type=(s,text)=>{const el=find(s);el.value=text;el.dispatchEvent(new Event('input',{bubbles:true}))};
 const before=JSON.stringify(D);
 openPage('product');stage(0);act('next');stage(0);
 click('[data-pm="example"][data-index="0"]');check($('pm-name').value==='股智控','实际示例');
 act('prompt');check($('pmPromptText').value.includes('股智控'),'初始需求提示词');
 $('pmAI').value='Codex';$('pmAI').dispatchEvent(new Event('change'));check($('pmPromptText').value.includes('AGENTS.md'),'切换助手');
 act('close');act('next');stage(1);
 check($('pm-audience').value.includes('投资者'),'领域推荐');
 click('[data-pm="answer"][data-k="audience"][data-index="1"]');check($('pm-audience').value==='个人新手','引导问答');
 type('#pm-pain','难以复盘历史交易');act('suggest');check($('pm-pain').value==='难以复盘历史交易','保留人工内容');
 act('next');stage(2);
 check(document.querySelectorAll('[data-pm-feature]').length===5,'初始功能清单');
 click('[data-pm-feature="F-001"]');click('[data-pm-feature="F-002"]');act('next');stage(2);
 click('[data-pm-feature="F-001"]');click('[data-pm-feature="F-002"]');
 act('add');act('saveFeature');check($('pmError').textContent.length>0,'必填');
 type('#pm-featureName','复核 <img>');type('#pm-description','输入与输出 "测试"');type('#pm-acceptance','提交后核对列表');
 act('saveFeature');check(!find('#pmRoot img'),'功能文本转义');
 click('[data-pm="edit"][data-fid="F-006"]');type('#pm-featureName','已改名');act('saveFeature');
 check(find('#pmRoot').textContent.includes('已改名'),'编辑功能');
 click('[data-pm="remove"][data-fid="F-006"]');act('confirm');
 check(document.querySelectorAll('[data-pm-feature]').length===5,'删除');
 act('next');stage(3);
 for(const el of document.querySelectorAll('.pmMNav button')){
  el.click();check(el.getAttribute('aria-pressed')==='true','原型导航');
  click('[data-mock="add"]');check(find('.pmMStatus.pmBad'),'空输入拦截');
  type('[data-label]','测试 <b>标记</b>');click('[data-mock="add"]');
  check(document.querySelectorAll('.pmMRow').length===3&&!find('.pmMRow b'),'原型添加和转义');
  click('[data-mock="toggle"]');check(find('[data-mock="toggle"]').getAttribute('aria-pressed')==='true','切换状态');
  click('[data-mock="remove"]');click('[data-mock="remove"]');click('[data-mock="reset"]');
  check(document.querySelectorAll('.pmMRow').length===2,'重置样例');
 }
 click('[data-feature="F-001"]');type('[data-label]','新增组合');type('[data-count]','50');click('[data-mock="add"]');
 check(find('.pmMTiles').textContent.includes('370')&&find('.pmMPlug').textContent.includes('13.5%'),'份额图');
 click('[data-feature="F-002"]');click('[data-filter="1"]');
 check(document.querySelectorAll('.pmMRow').length===1,'待复盘筛选');
 click('[data-feature="F-003"]');type('[data-sim]','7');
 check(find('[data-notify]').textContent.includes('样例提醒 A'),'触发状态');
 type('#pm-feedback','保留持仓样例，复查提示语');act('revise');stage(2);act('next');stage(3);act('next');stage(4);
 click('#pmReviewed');check($('pmReviewed').checked&&find('#pmRoot').textContent.includes('product approve --revision'),'人工核对');
 const BlobType=window.Blob,anchorClick=HTMLAnchorElement.prototype.click;
 let last='',captured={};
 try{
  window.Blob=class extends BlobType{constructor(chunks,opt){super(chunks,opt);last=chunks.join('')}};
  HTMLAnchorElement.prototype.click=function(){captured[this.download]=last};
  act('backup');act('json');act('html');
  const p=JSON.parse(captured['product-plan.json']),html=captured['product-prototype.html'];
  check(p.reviewed&&p.history.length>1&&p.feedback&&p.features.length===5,'JSON 范围和试用反馈');
  check(JSON.parse(captured['product-workspace.json']).versions.length>0,'工作区快照');
  check(/name="ai-kit-plan" content="[0-9a-f]{8}"/.test(html)&&p.features.every(f=>html.includes('data-feature="'+f.id+'"')),'原型编号完整');
  check(html.includes('Content-Security-Policy')&&html.includes('function mockApp'),'独立原型');
  click('[data-pm="step"][data-index="2"]');click('[data-pm-feature="F-005"]');
  act('next');stage(3);act('next');stage(4);check(!$('pmReviewed').checked,'修改后重新核对');
  act('json');check(JSON.parse(captured['product-plan.json']).features.length===4,'排除项不进入交付');
  click('[data-pm="restore"][data-index="0"]');act('confirm');stage(2);
  check(document.querySelectorAll('[data-pm-feature]').length===6,'还原历史快照');
 }finally{window.Blob=BlobType;HTMLAnchorElement.prototype.click=anchorClick}
 click('[data-pm="step"][data-index="0"]');click('[data-pm="example"][data-index="1"]');act('confirm');
 act('next');act('next');act('next');stage(3);
 click('[data-slot="周三 14:00"]');click('[data-mock="add"]');
 check(find('[data-slot="周三 14:00"]').disabled,'已约时段');
 type('[data-label]','周三 14:00');click('[data-mock="add"]');check(find('.pmMStatus').textContent.includes('冲突'),'重约检查');
 check(JSON.stringify(D)===before,'项目只读');
 openPage('home');
})();
