'use strict';
const $ = id => document.getElementById(id);
const all = (selector,root=document) => [...root.querySelectorAll(selector)];
const iconPaths = {
  layers:'M2 7 12 2 22 7 12 12Z M2 12 12 17 22 12 M2 17 12 22 22 17',
  books:'M3 4H7V21H3Z M10 3H13V21H10Z M16 5 19 4 23 20 20 21Z',
  flag:'M5 22V4Q9 1 13 4T21 4V14Q17 17 13 14T5 14',
  gear:'M9 5 10 2H14L15 5 18 6 21 6 23 10 20 12 20 14 22 17 19 20 16 19 14 22H10L8 19 5 20 2 17 4 14 4 12 1 10 3 6 6 6Z M15.5 12 A3.5 3.5 0 1 1 8.5 12 A3.5 3.5 0 1 1 15.5 12',
  shield:'M12 2 21 6V11Q21 18 12 22Q3 18 3 11V6Z M8 12 11 15 16 9',
  folder:'M2 7V5Q2 4 4 4H9L12 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z',
  folderPlus:'M2 7V5Q2 4 4 4H9L12 7H20Q22 7 22 9V18Q22 20 20 20H4Q2 20 2 18Z M9 13H15 M12 10V16',
  paper:'M14 2H5V22H20V8Z M14 2V8H20 M9 13H16 M9 17H14',
  key:'M21 8A6 6 0 1 0 9.5 10L2 17V22H7V19H10V16L13.2 13.7A6 6 0 0 0 21 8 M16 7L16.5 7.5',
  clipboard:'M9 5H6Q4 5 4 7V20Q4 22 6 22H18Q20 22 20 20V7Q20 5 18 5H15 M9 3H15V7H9Z M9 12H15 M9 16H13',
  arrow:'M4 12H20 M14 6 20 12 14 18',right:'M9 5 16 12 9 19',close:'M6 6 18 18 M6 18 18 6',
  plus:'M5 12H19 M12 5V19',check:'M5 12 10 17 20 7',
  external:'M13 4H5Q3 4 3 6V19Q3 21 5 21H18Q20 21 20 19V13 M10 14 21 3 M15 3H21V9',
  download:'M12 2V15 M7 10 12 15 17 10 M3 16V21H21V16',
  search:'M17 10A7 7 0 1 1 3 10A7 7 0 1 1 17 10 M15 15 22 22',
  clock:'M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12 M12 6V12L16 14'
};
function paint(root=document) {
  for(const icon of all('i[data-icon]',root)){
    const c=document.createElement('canvas'); c.width=c.height=72;
    icon.replaceChildren(c); icon.setAttribute('aria-hidden','true');
    const ctx=c.getContext('2d');ctx.scale(3,3);ctx.strokeStyle=getComputedStyle(icon).color;
    ctx.lineWidth=icon.dataset.icon==='check'?3:1.8;ctx.lineCap=ctx.lineJoin='round';
    ctx.stroke(new Path2D(iconPaths[icon.dataset.icon]));
  }
}
const token=location.hash.slice(1)||sessionStorage.getItem('session');
if(token)sessionStorage.setItem('session',token);
history.replaceState(null,'','/');
const num=n=>Number(n||0).toLocaleString('en-US');
const leaf=s=>s.split(/[\\/]/).filter(Boolean).pop()||s;
const pad=n=>String(n).padStart(2,'0');
const txt=(id,s)=>$(id).textContent=s;
const el=(tag,cls='',s='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=s;return n};
const ico=name=>{const n=el('i');n.dataset.icon=name;return n};
const show=(id,yes)=>$(id).hidden=!yes;
const on=(id,fn)=>$(id).onclick=fn;
let alertTimer;
function notify(message){
  clearTimeout(alertTimer);
  const toast=$('toast');
  (document.querySelector('dialog[open]')||document.body).append(toast);
  txt('toast',message);show('toast',true);
  alertTimer=setTimeout(()=>show('toast',false),6500);
}
async function api(route,data={}){
  const response=await fetch('/'+route,{method:'POST',headers:{'X-zPYQ':token,'Content-Type':'application/json'},body:JSON.stringify(data)});
  const value=await response.json();
  if(!response.ok)throw Error(value.error||'Reopen zPYQ using run.bat.');
  return value;
}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();notify(e.reason?.message||'Could not complete this action.');});
let sources=[],suggested='',view='home',state={},busy=false,rows=[],page=0,filtered=[],editing=-1;
function switchView(id){
  view=id;
  for(const s of all('main > section'))s.hidden=s.id!==id;
  for(const button of all('[data-tab]')){
    const active=button.dataset.tab===id||button.dataset.tab==='home'&&['progress','done'].includes(id);
    button.classList.toggle('active',active);button.setAttribute('aria-current',active?'page':'false');
  }
  paint(document.querySelector('nav'));window.scrollTo(0,0);
}
function home(){
  switchView(busy?'progress':'home');
}
function updateHistory(){
  const last=state.last||{};
  show('recent',!!last.total);
  show('reviewCount',!!last.review);txt('reviewCount',num(last.review));
  if(last.total){
    txt('recentName',(last.cancelled?'Stopped run':'Last run')+' · '+num(last.processed)+' PDFs');
    txt('recentDetail',num(last.copied)+' copied  ·  '+num(last.paired)+' keys paired  ·  '+num(last.review)+' to review');
  }
}
function drawSources(){
  const box=$('folders');box.replaceChildren();
  for(const path of sources){
    const row=el('div','entry'),picture=el('span','pickIcon'),name=el('div','grow'),remove=el('button','icon');
    picture.append(ico('folder'));name.append(el('strong','',leaf(path)),el('span','muted',path));name.title=path;
    remove.append(ico('close'));remove.title='Remove '+leaf(path);remove.setAttribute('aria-label',remove.title);
    remove.onclick=()=>{sources=sources.filter(s=>s!==path);drawSources()};
    row.append(picture,name,remove);box.append(row);
  }
  txt('pickText',sources.length?'Add another folder':'Choose a folder');
  paint(box);
}
function addFolder(path){
  path=path.replace(/^"(.*)"$/,'$1');
  if(!path)return;
  if(sources.includes(path))return notify('That folder is already included.');
  if(!sources.length&&(!$('destination').value||$('destination').value===suggested)){
    const base=path.replace(/[\\/]+$/,'');
    suggested=(!base||/^[a-z]:$/i.test(base))?path+'zPYQ Sorted':base+' - Sorted';
    $('destination').value=suggested;
  }
  sources.push(path);drawSources();
}
async function pick(button,source){
  button.disabled=true;
  try{
    const {path}=await api('pick');
    if(!path)return;
    if(source)addFolder(path);else $('destination').value=path;
  }finally{button.disabled=false}
}
on('pick',()=>pick($('pick'),true));on('browse',()=>pick($('browse'),false));
on('paste',()=>{$('source').value='';$('manual').showModal();$('source').focus()});
$('pathForm').onsubmit=e=>{e.preventDefault();addFolder($('source').value);$('manual').close()};
on('options',()=>$('settings').showModal());
on('saveSettings',()=>$('settings').close());
for(const b of all('[data-close]'))b.onclick=()=>b.closest('dialog').close();
on('brand',home);on('again',home);on('backHome',home);
for(const button of all('[data-tab]'))button.onclick=()=>button.dataset.tab==='home'?home():library(button.dataset.tab);
for(const button of all('[data-open]'))button.onclick=()=>api('open',{kind:'folder'});
on('see',()=>library('library'));
on('checkResults',()=>library(state.last.review?'review':'library'));
const stages=['finding','reading','pairing','copying'];
const headlines=['Finding PDFs…','Reading papers…','Matching answer keys…','Saving sorted copies…'];
const notes=['Looking through your folders and subfolders.','Checking academic years, branches, subjects and exam types.','Comparing filenames, course codes and exam sessions.','Checking each copy against its original.'];
function duration(sec){
  sec=Math.max(0,Math.round(sec));
  if(sec>=3600)return Math.floor(sec/3600)+'h '+pad(Math.floor(sec/60)%60)+'m';
  return Math.floor(sec/60)+'m '+pad(sec%60)+'s';
}
function progress(){
  const idx=stages.indexOf(state.stage);
  txt('stage',headlines[idx]);txt('stageNote',notes[idx]);txt('percent',state.percent+'%');
  txt('detail',state.detail);$('detail').title=state.detail;
  if(idx===0)$('meter').removeAttribute('value');else $('meter').value=state.percent;
  txt('remaining',state.total?num(state.done)+' / '+num(state.total)+' PDFs · '+num(state.total-state.done)+' remaining':'Counting files…');
  let time=duration(state.elapsed)+' elapsed';
  // The bar covers several stages. Estimate this stage from its own throughput.
  if((idx===1||idx===3)&&state.done>=5&&state.done<state.total&&state.stageSeconds>2){
    time+=' · about '+duration(state.stageSeconds*(state.total-state.done)/state.done)+' left '+(idx===1?'to read':'to save');
  }
  const info=[];
  if(idx===1&&state.backend)info.push(state.backend);
  if(state.cached)info.push(num(state.cached)+' OCR results reused');
  if(state.gpuWarning)info.push(state.gpuWarning);
  txt('scanInfo',info.join(' · '));show('scanInfo',!!info.length);
  txt('time',time);
  all('#milestones span').forEach((v,i)=>v.className=i<idx?'past':i===idx?'current':'');
}
function finished(){
  if(state.stage==='error'){home();notify(state.detail);return}
  if(state.stage==='cancelled'&&!state.copied&&!state.existing&&!state.failed){home();notify('Stopped. Completed OCR results are saved for the next run.');return}
  const r=state.last;
  switchView('done');
  const partial=r.cancelled||r.failed||r.warningCount||!r.copied&&!r.existing;
  txt('finished',r.cancelled?'Sorting stopped':r.failed||r.warningCount?'Finished with issues':!r.copied&&!r.existing?'No papers exported':'Your papers are organized');
  const seal=document.querySelector('.seal');seal.replaceChildren(ico(partial?'flag':'check'));paint(seal);
  txt('outcome',num(r.processed)+' of '+num(r.total)+' PDFs processed. Your originals are unchanged.');
  $('metrics').replaceChildren();
  for(const [key,label] of [['copied','New copies'],['existing','Already saved'],['paired','Keys paired'],['review','To review']]){
    const cell=el('div','',label);cell.prepend(el('b','',num(r[key])));$('metrics').append(cell);
  }
  if(r.cached) $('outcome').textContent+=' Reused '+num(r.cached)+' OCR results.';
  txt('savedPath',r.output);
  const messages=[];
  if(r.gpuWarning)messages.push(r.gpuWarning);
  if(r.failed)messages.push(num(r.failed)+' failed. Check Review for details.');
  if(r.warningCount)messages.push(num(r.warningCount)+' folder warnings. '+r.warnings[0]);
  if(r.other)messages.push(num(r.other)+' files outside ESE and RE-ESE skipped. See Library.');
  txt('alerts',messages.join(' '));
  txt('checkResults',r.review?'Review '+num(r.review)+' files':'View library');
}
let timer;
async function poll(initial=false){
  clearTimeout(timer);
  try{
    const data=await api('state');
    const wasBusy=busy;
    state=data;busy=state.running;
    if(initial){
      sources=state.settings.sources;$('destination').value=state.settings.output;
      // Keep a previous flat library separate from the website export.
      if(state.settings.output && !state.settings.layout){
        $('destination').value=state.settings.output.replace(/[\\/]+$/,'')+' - Website';
      }
      if(sources.length&&state.settings.output===sources[0]+' - Sorted')suggested=state.settings.output;
      drawSources();
      $('ocr').checked=state.settings.ocr&&state.hasOCR;
      $('ocr').disabled=!state.hasOCR;
      $('gpu').checked=(state.settings.gpu!==false||!state.hasCPU)&&!!state.hasGPU;
      $('gpu').disabled=!state.hasGPU||!state.hasCPU||!$('ocr').checked;
      $('ocr').onchange=()=>{$('gpu').disabled=!state.hasGPU||!state.hasCPU||!$('ocr').checked};
      txt('ocrHelp',state.hasOCR?'Only unclear first pages need OCR. Changes apply on the next run.':'No OCR engine detected. Digital text and filenames still work. Install Tesseract for CPU recognition.');
      txt('gpuHelp',state.hasGPU?(state.hasCPU?'GPU setup passed. Tesseract will take over if GPU recognition fails.':'GPU setup passed. Install Tesseract for CPU fallback.'):'For NVIDIA acceleration on Windows, run setup_gpu.bat once and restart zPYQ.');
    }
    if(initial||wasBusy!==busy)updateHistory();
    if(busy){if(view!=='progress')switchView('progress');progress()}
    else if(wasBusy)finished();
  }catch(e){notify('Cannot reach zPYQ. Check that run.bat is still running.')}
  timer=setTimeout(()=>poll(),busy?350:30000);
}
on('start',async()=>{
  if(!sources.length)return $('pick').click();
  const output=$('destination').value.trim().replace(/^"(.*)"$/,'$1');
  if(!output)return $('browse').click();
  $('start').disabled=true;clearTimeout(timer);
  try{
    const fallback={academic:$('defaultAcademic').value,sem:$('defaultSem').value,
                    branch:$('defaultBranch').value,exam:$('defaultExam').value};
    state=await api('start',{sources,output,fallback,ocr:$('ocr').checked,gpu:!state.hasGPU||$('gpu').checked});
    for(const id of ['defaultAcademic','defaultSem','defaultBranch','defaultExam'])$(id).value='';
    $('defaults').open=false;
    busy=true;$('cancel').disabled=false;txt('cancel','Stop');switchView('progress');
    if(state.running)progress();
  }finally{$('start').disabled=false;await poll()}
});
on('cancel',async()=>{$('cancel').disabled=true;txt('cancel','Stopping…');await api('stop')});
const needs=r=>!!(r.error||(r.reason&&r.role!=='Other'));
function option(select,label,value){select.add(new Option(label,value))}
async function library(which){
  if(busy)return notify('Your results will be available when sorting finishes.');
  rows=(await api('rows')).map((r,index)=>({...r,index}));
  const review=which==='review';
  switchView('results');view=which;
  for(const button of all('[data-tab]')){
    const active=button.dataset.tab===which;button.classList.toggle('active',active);
    button.setAttribute('aria-current',active?'page':'false');
  }
  paint(document.querySelector('nav'));
  txt('tableTitle',review?'Review':'Library');
  const subset=review?rows.filter(needs):rows;
  show('tableBox',!!subset.length);show('tableActions',!!subset.length);show('empty',!subset.length);
  txt('noFiles',!rows.length?'Your sorted papers will appear here.':'All caught up. No files need review.');
  txt('resultText',!rows.length?'':review?'These originals are outside the export. File a paper first, then link its answer key.':'Latest run · '+new Date(state.last.finished).toLocaleString()+' · '+num(rows.length)+' PDFs');
  if(!subset.length)return;
  $('search').value='';
  const sem=$('semester'),type=$('type');sem.replaceChildren();type.replaceChildren();
  option(sem,'All semesters','');option(type,'All types','');
  for(const s of [...new Set(subset.map(r=>r.sem).filter(Boolean))].sort((a,b)=>a-b))option(sem,'Semester '+s,s);
  for(const role of [...new Set(subset.map(r=>r.role))])option(type,role,role);
  filter();
}
function filter(){
  const query=$('search').value.toLowerCase().trim().split(/\s+/);
  filtered=rows.filter(r=>{
    if(view==='review'&&!needs(r))return false;
    if($('semester').value&&r.sem!==$('semester').value)return false;
    if($('type').value&&r.role!==$('type').value)return false;
    const haystack=[r.subject,r.shortSubject,r.branch,r.academic,r.study,r.code,r.year,r.session,r.exam,r.path,r.role,r.reason,r.output,r.error].join(' ').toLowerCase();
    return query.every(term=>haystack.includes(term));
  });
  filtered.sort((a,b)=>(a.output||a.path).localeCompare(b.output||b.path,undefined,{numeric:true}));
  page=0;renderList();
}
const chunk=30;
function renderList(){
  const list=$('list');list.replaceChildren();
  if(!filtered.length)list.append(el('div','empty','No PDFs match these filters.'));
  for(const r of filtered.slice(page*chunk,(page+1)*chunk)){
    const item=el('div','item'),key=r.role==='Answer key',image=el('span','square'+(key?' key':'')),description=el('div','grow');
    image.append(ico(key?'key':'paper'));
    const title=r.subject||leaf(r.path),caption=[r.role,r.academic,r.branch,r.sem?'Sem '+r.sem:'',r.session,r.year,r.exam,r.code,r.variant?'Set '+r.variant:''].filter(Boolean).join(' · ');
    description.append(el('b','',title),el('span','muted',caption));
    description.title=(r.output||r.path)+'\n'+r.path;
    if(needs(r))description.append(el('span','muted',r.error||r.reason+' · '+leaf(r.path)));
    const tag=el('span','tag'+(needs(r)?' warn':''),r.error?'Failed':needs(r)?'Review':r.status);
    const open=el('button','small',r.output?'Open PDF':'Open original');
    open.onclick=()=>api('open',{index:r.index,kind:r.output?'copy':'source'});
    item.append(image,description,tag,open);
    if(needs(r)&&!r.error){
      const file=el('button','small','File now');file.onclick=()=>edit(r);item.append(file);
    }
    list.append(item);
  }
  paint(list);txt('count',filtered.length?num(page*chunk+1)+'–'+num(Math.min(filtered.length,(page+1)*chunk))+' of '+num(filtered.length):'0 results');
  $('prev').disabled=!page;$('next').disabled=(page+1)*chunk>=filtered.length;
}
on('prev',()=>{page--;renderList();window.scrollTo(0,0)});
on('next',()=>{page++;renderList();window.scrollTo(0,0)});
$('search').oninput=filter;$('semester').onchange=$('type').onchange=filter;
on('csv',()=>{
  const fields=['path','output','role','subject','shortSubject','branch','study','sem','code','academic','year','session','exam','variant','partner','status','reason','error'];
  const quote=s=>'"'+String(s).replace(/^(?=\s*[=+@-])/,"'").replaceAll('"','""')+'"';
  const lines=[fields.join(','),...filtered.map(r=>fields.map(f=>quote(r[f]??'')).join(','))];
  const url=URL.createObjectURL(new Blob(['\ufeff'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'}));
  const a=el('a');a.href=url;a.download='zPYQ-inventory.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
});
function edit(r){
  editing=r.index;txt('why',r.reason);txt('filename',leaf(r.path));$('filename').title=r.path;
  $('role').value=r.role==='Answer key'?'key':'paper';
  for(const id of ['subject','academic','sem','branch','exam'])$(id).value=r[id]||'';
  $('filterPaper').value=r.subject;$('role').onchange();$('fix').showModal();
}
for(const id of ['sem','defaultSem']){
  option($(id),id==='sem'?'Select semester':'Detect only','');
  for(let n=1;n<=12;n++)option($(id),'Sem '+n,n);
}
function matches(){
  const target=$('match'),terms=$('filterPaper').value.toLowerCase().split(/\s+/);
  target.replaceChildren();
  for(const r of rows){
    if(r.role!=='Paper'||needs(r)||!r.output)continue;
    const label=[r.academic,r.branch,r.exam,r.subject,'Sem '+(r.sem||'?'),leaf(r.output),leaf(r.path)].join(' · ');
    if(terms.every(s=>label.toLowerCase().includes(s)))option(target,label,r.index);
  }
  if(!target.options.length)option(target,'No matches. Try a shorter search.','');
  target.selectedIndex=-1;
}
$('filterPaper').oninput=matches;
$('role').onchange=()=>{
  const key=$('role').value==='key';show('metadata',!key);show('linking',key);
  for(const id of ['academic','branch','exam','subject','sem'])$(id).disabled=key;
  if(key)matches();
};
on('inspect',()=>api('open',{kind:'source',index:editing}));
on('previewMatch',()=>$('match').value?api('open',{kind:'copy',index:Number($('match').value)}):notify('Select a paper first.'));
$('edit').onsubmit=async e=>{
  e.preventDefault();const data={index:editing};
  if($('role').value==='key'){
    if(!$('match').value)return notify('Select a matching paper first.');
    data.link=Number($('match').value);
  }else for(const id of ['academic','branch','exam','subject','sem'])data[id]=$(id).value;
  await api('resolve',data);$('fix').close();state=await api('state');updateHistory();await library(view);notify('Organized copy saved.');
};
paint();poll(true);
