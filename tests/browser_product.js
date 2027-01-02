// 在隔离的浏览器配置中拦截复制，验证工作台与独立导出的全部入口。
// 只对测试页操作，不读写系统剪贴板，不把项目数据发往其他服务。
;(()=>{
 'use strict';
 const check=(ok,label)=>{if(!ok)throw new Error('产品经理 · '+label)};
 const find=s=>document.querySelector(s);
 const all=s=>Array.from(document.querySelectorAll(s));
 const click=s=>{const el=find(s);check(el,'未找到 '+s);el.click()};
 const embedded=typeof D!=='undefined';
 const model=embedded?D:JSON.parse(find('#pmModel').textContent);
 const before=JSON.stringify(model);
 const stages=model.productStages, examples=model.productExamples;
 const keys=['create','revise','gaps','docs','audit','develop'];
 const titles=['生成原型','修改原型','检查遗漏','生成开发文档','核对一致性','开始开发'];
 const stage=i=>click('#pmStages [data-n="'+i+'"]');
 const width=label=>{
  check(document.documentElement.scrollWidth<=innerWidth+1,'页面超宽 '+label);
  for(const el of all('#resume[open],#resume[open] #resumeBody,#pmProgress:not([hidden]),#pmStages,#pmWork,.heroContent,#pmExamples,#pmModal[open],#pmModal[open] .dialogbody')){
   check(el.scrollWidth<=el.clientWidth+1,'容器超宽 '+label+' '+(el.id||el.className));
  }
 };
 if(embedded){
  openPage('product');
  check(find('#pmNav').getAttribute('aria-current')==='page','主导航高亮');
  check(find('#intro').innerText.includes('Claude Code')&&find('#intro').innerText.includes('Codex'),'工具说明');
 }else{
  check(!find('#model')&&!find('#pmNav')&&document.body.classList.contains('pmStandalone'),'独立页模式');
  check(Object.keys(model).sort().join(',')==='productActions,productExamples,productPrompts,productStages','独立版只含通用资料');
 }
 check(find('#pmReview').hidden,'未启用审核时隐藏状态框');
 check(stages.map(s=>s.key).join(',')===keys.join(',')&&stages.map(s=>s.nav).join(',')===titles.join(','),'六个阶段');
 check(all('#pmStages button').length===6&&all('#pmExamples button').length===5,'阶段和示例入口');
 check(examples.map(x=>x[0]).join(',')==='聊天软件,门店预约,企业审批,桌面软件,命令行工具','五组项目');
 check(!find('#pmRoot input,#pmRoot textarea,#pmRoot select,[data-pm="legacy"]'),'没有前置表单和旧版入口');
 const selected=i=>{
  const current=all('#pmStages [aria-current="step"]');
  check(current.length===1&&+current[0].dataset.n===i,'所选阶段 '+keys[i]);
  check(find('#pmHeadline').textContent===stages[i].h&&find('#pmCopy').textContent===stages[i].copy,'阶段内容 '+keys[i]);
  check(find('#pmArt svg')&&find('#pmStep').innerText.includes('0'+(i+1)),'阶段插图和编号 '+keys[i]);
 };
 selected(0);
 check(!!model.productActions.gaps&&!!model.productActions.audit,'报告保存提示词');
 if(embedded){
  check(!find('#pmProgress').hidden&&all('#pmStages .pmState').length===6,'项目进度');
  click('#pmEvidence');check(all('#pmDb .pmPath').length===6,'六阶段依据');
  width('查看依据');click('#pmClose');
  click('#pmSuggest');selected(model.design.next);
 }else check(find('#pmProgress').hidden,'独立工作台不含项目现场');
 click('#pmHelp');check(find('#pmModal').open&&all('#pmDb .guide').length===6,'使用指南');
 width('指南');click('#pmDf [data-close]');check(!find('#pmModal').open,'退出使用指南');
 const writes=[];
 const capture=text=>writes.push(text);
 const clipboard=Object.getOwnPropertyDescriptor(navigator,'clipboard'),command=document.execCommand;
 function verifyCopy(selector,i){
  const count=writes.length;
  click(selector);
  check(writes.length===count+1&&writes[count]===model.productPrompts[keys[i]],'复制正文 '+keys[i]+' '+selector);
 }
 function checkPreview(i){
  const el=find('#pmFull');
  check(find('#pmModal').open&&el&&!el.children.length&&el.textContent===model.productPrompts[keys[i]],'查看原文 '+keys[i]);
  width('全文 '+keys[i]);
 }
 try{
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:capture}});
  for(let i=0;i<keys.length;i++){
   stage(i);selected(i);
   for(let j=0;j<examples.length;j++){
    click('#pmExamples [data-e="'+j+'"]');
    check(all('#pmExamples [aria-pressed=true]').length===1&&+find('#pmExamples [aria-pressed=true]').dataset.e===j,'切换项目');
    const text=find('#pmQuote').textContent;
    check(text&&text===examples[j][2][i]&&!model.productPrompts[keys[i]].includes(text),'示例与正文隔离 '+i+'/'+j);
    verifyCopy('#pmCopy',i);
    width(keys[i]+' '+examples[j][0]);
   }
   click('#pmPreview');checkPreview(i);
   verifyCopy('#pmDf [data-copy]',i);
   click('#pmClose');check(!find('#pmModal').open,'关闭全文');
   const links=all('#pmNext button').map(b=>+b.dataset.next);
   check(links.join(',')===stages[i].next.join(','),'后续入口 '+keys[i]);
   for(const dest of links){
    click('#pmNext [data-next="'+dest+'"]');selected(dest);
    check(find('#pmQuote').textContent===examples[4][2][dest],'跨阶段保留示例');
    stage(i);
   }
  }
  click('#pmAll');
  check(all('#pmDb [data-copy]').length===6,'全部提示词');
  width('全部提示词');
  for(let i=0;i<keys.length;i++){
   verifyCopy('#pmDb [data-copy="'+i+'"]',i);
   click('#pmDb [data-read="'+i+'"]');checkPreview(i);
   click('#pmDf [data-list]');
  }
  check(writes.length===42,'主按钮三十次、全文六次、清单六次');
  click('#pmClose');
  for(const i of [2,4]){
   stage(i);
   const expected=model.productActions[keys[i]];
   check(!find('#pmSave').hidden,'保存报告入口');
   click('#pmRecord');check(writes[writes.length-1]===expected,'保存报告正文');
   click('#pmReadRecord');check(find('#pmFull').textContent===expected,'预览保存提示词');
   click('#pmDf [data-copy]');check(writes[writes.length-1]===expected,'保存报告预览复制');
   width('报告保存');click('#pmClose');
  }
  if(embedded){
   openPage('home');click('#resumeOpen');
   check(find('#resume').open&&find('#resumeFacts').textContent.includes(model.project.name),'首页恢复详情');
   for(const key of ['continue','move','switch']){
    click('[data-resume="'+key+'"]');
    const expected=model.resume.prompts[key];
    check(expected&&expected===writes[writes.length-1]&&find('#resumePrompt').value===expected,'恢复正文 '+key);
   }
   width('恢复详情');click('#resumeClose');openPage('product');
  }
  // 模拟浏览器禁用异步接口，检查原生选区的实际内容。
  navigator.clipboard.writeText=()=>{throw Error('拒绝访问')};
  let selectedText='';
  document.execCommand=cmd=>{
   const el=document.activeElement;
   selectedText=el.value.slice(el.selectionStart,el.selectionEnd);
   return cmd==='copy';
  };
  stage(1);click('#pmCopy');
  check(selectedText===model.productPrompts.revise&&find('#pmCopy').textContent.includes('已复制'),'选区复制');
  check(!find('#pmRoot textarea'),'临时选区清理');
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:undefined});
  document.execCommand=()=>false;
  stage(4);click('#pmRecord');
  check(find('#pmFull').textContent===model.productActions.audit&&String(getSelection())===model.productActions.audit,'手动复制保存提示词');
  click('#pmClose');
  if(embedded){
   openPage('home');click('#resumeOpen');click('[data-resume="move"]');
   const manual=find('#resumePrompt');
   check(find('#resumePreview').open&&manual.value.slice(manual.selectionStart,manual.selectionEnd)===model.resume.prompts.move,'手动复制恢复提示词');
   width('手动恢复');click('#resumeClose');openPage('product');
  }
  stage(3);click('#pmCopy');
  checkPreview(3);
  check(find('#pmDb .warm').textContent.includes('Ctrl+C')&&String(getSelection())===model.productPrompts.docs,'手动复制');
  getSelection().removeAllRanges();click('#pmDf [data-select]');
  check(String(getSelection())===model.productPrompts.docs,'重新全选');
  getSelection().removeAllRanges();
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:capture}});
  verifyCopy('#pmDf [data-copy]',3);click('#pmClose');
 }finally{
  if(clipboard)Object.defineProperty(navigator,'clipboard',clipboard);else delete navigator.clipboard;
  document.execCommand=command;
 }
 if(embedded){
  click('#pmPreview');openPage('home');
  check(!find('#pmRoot')&&!find('#pmTools')&&!find('dialog[open]'),'离开时不残留弹窗、工具或通知');
  openPage('product');selected(3);
  check(find('#pmQuote').textContent===examples[4][2][3],'页面切回保留当前选择');
  click('#refresh');selected(0);
  check(find('#pmQuote').textContent===examples[0][2][0],'离线重置');
  openPage('home');
 }
 check(JSON.stringify(model)===before,'不更改原始模型或审批信息');
})();
