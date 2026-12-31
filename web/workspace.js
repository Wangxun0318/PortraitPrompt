// Per-origin browser workspace. Never store user prompts in the generated HTML.
const prefix='xunsense_33_'+(HAS_API?'server':'static')+'_';
let sessionOnly=false, tracking=false, baseline='', lastTyping=0;
const undoStack=[],redoStack=[];
function readLocal(key,fallback){
  try{return JSON.parse(localStorage.getItem(prefix+key) || 'null') ?? fallback;}
  catch{sessionOnly=true;return fallback;}
}
function persist(key,data){
  try{localStorage.setItem(prefix+key,JSON.stringify(data));}
  catch{sessionOnly=true;}
  $('draftStatus').textContent=sessionOnly?tr('仅本次会话','Session only'):tr('草稿已保存','Draft saved');
}
function readList(key){
  const list=readLocal(key,[]);
  return Array.isArray(list)?list:[];
}
const validRecord=item=>item?.data?.values&&typeof item.prompt==='string';
const recent=readList('history').filter(validRecord).slice(0,50);
const favorites=readList('favorites').filter(validRecord);
function snapshot(){
  const values={};
  for(const [key,i] of Object.entries(state)){
    if(i)values[key]=getCustomInfo(key,i)?.id ?? fields[key][i][0];
  }
  return {values,lang,outputMode,optimize,activeTab,
    manual:{...Object.fromEntries(manualByTab),[activeTab]:{...overrides}},
    notes:{...Object.fromEntries(notes),[notesKey()]:extra}};
}
function checkpoint(typing=false){
  if(!tracking)return;
  const next=snapshot(), encoded=JSON.stringify(next);
  if(encoded===baseline)return;
  const now=Date.now();
  if(baseline && (!typing || now-lastTyping>700)){
    undoStack.push(baseline);
    if(undoStack.length>30)undoStack.shift();
  }
  lastTyping=typing?now:0;
  redoStack.length=0;
  baseline=encoded;
  persist('draft',next);
  updateTools();
}
function restore(data){
  if(!data?.values || !SUBJECT_TABS.some(t=>t.id===data.activeTab))return false;
  closeAnyCombo();
  activeTab=data.activeTab;
  lang=data.lang==='en'?'en':'zh';
  outputMode=['en','zh'].includes(data.outputMode)?data.outputMode:'auto';
  optimize=data.optimize!==false;
  let missing=0;
  for(const k of Object.keys(fields)){
    const value=data.values[k];
    let i=0;
    if(value){
      i=fields[k].findIndex((row,n)=>n<builtinCounts[k]?row[0]===value:getCustomInfo(k,n)?.id===value);
      if(i<0){missing++;i=0;}
    }
    state[k]=i;
  }
  manualByTab.clear();notes.clear();
  for(const [k,v] of Object.entries(data.manual||{}))manualByTab.set(k,{...v});
  for(const [k,v] of Object.entries(data.notes||{}))if(typeof v==='string')notes.set(k,v);
  overrides=manualByTab.get(activeTab)||{};
  extra=notes.get(notesKey())||'';
  document.querySelectorAll('.tab-btn').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.tab===activeTab)));
  document.querySelectorAll('.tab-panel').forEach(p=>p.hidden=p.dataset.tab!==activeTab);
  applyLanguage(lang);
  if(missing)notify(tr('部分词条已删除，已设为不指定','Missing terms were reset to Unspecified.'));
  return true;
}
function travel(from,to){
  if(!from.length||!ready())return;
  to.push(baseline);
  tracking=false;
  try{restore(JSON.parse(from.pop()));}finally{tracking=true;}
  baseline=JSON.stringify(snapshot());lastTyping=0;
  persist('draft',JSON.parse(baseline));updateTools();
}
function updateTools(){
  $('undo').disabled=!undoStack.length;
  $('redo').disabled=!redoStack.length;
  $('outputMode').value=outputMode;
  $('paper').setAttribute('lang',outputLang());
  $('outTitle').textContent=outputString('outTitle');
  const labels={undo:['撤销','Undo'],redo:['重做','Redo'],blank:['全部不指定','Clear all'],
    workspace:['我的方案','My plans'],modeLabel:['输出','Output'],follow:['跟随界面','Match UI'],
    bookTitle:['我的方案','My plans'],pin:['收藏当前','Save current'],bookClose:['关闭','Close'],
    pins:['收藏','Saved'],historyTab:['历史','Recent'],wipe:['清除历史','Clear history']};
  for(const [id,pair] of Object.entries(labels))$(id).textContent=tr(...pair);
  $('planName').placeholder=tr('方案名称（可选）','Plan name (optional)');
  $('planName').setAttribute('aria-label',$('planName').placeholder);
}
function recordUse(item){
  if(!item.prompt.trim())return;
  if(recent[0]?.prompt===item.prompt && JSON.stringify(recent[0].data)===JSON.stringify(item.data))recent.shift();
  recent.unshift(item);recent.splice(50);persist('history',recent);
}
function capture(){return {data:snapshot(),prompt:promptText(),time:Date.now()};}
let showingSaved=true;
function drawBook(saved){
  showingSaved=saved;
  const list=saved?favorites:recent, host=$('records');
  $('pins').setAttribute('aria-pressed',String(saved));
  $('historyTab').setAttribute('aria-pressed',String(!saved));
  $('wipe').hidden=saved||!list.length;
  host.replaceChildren();
  if(!list.length)host.append(node('p',saved?tr('收藏当前方案，稍后可恢复。','Save a plan to return to it later.'):
    tr('复制或导出后记录最近 50 份方案。','Your last 50 copied or exported plans appear here.'),'hint'));
  list.forEach((item,i)=>{
    const row=node('article'), head=node('div',undefined,'bar');
    head.append(node('strong',item.name||tabLabel(item.data.activeTab)),node('small',new Date(item.time).toLocaleString()));
    const actions=node('div',undefined,'row');
    actions.append(button(tr('恢复','Restore'),()=>{
      $('book').close();restore(item.data);
    },''),button(tr('删除','Delete'),async()=>{
      if(!await askUser(tr('删除这条记录？','Delete this entry?')))return;
      list.splice(i,1);persist(saved?'favorites':'history',list);drawBook(saved);
    }));
    row.append(head,node('p',item.prompt||tr('空白方案','Empty plan')),actions);
    host.append(row);
  });
}
$('workspace').onclick=()=>{
  if(!ready())return;
  drawBook(showingSaved);$('book').showModal();
};
$('bookClose').onclick=()=>$('book').close();
$('pins').onclick=()=>drawBook(true);
$('historyTab').onclick=()=>drawBook(false);
$('pin').onclick=()=>{
  const item=capture();
  item.name=$('planName').value.trim()||tabLabel(activeTab)+' · '+new Date().toLocaleTimeString();
  favorites.unshift(item);persist('favorites',favorites);
  $('planName').value='';drawBook(true);
};
$('wipe').onclick=async()=>{
  if(await askUser(tr('删除全部历史记录？收藏不受影响。','Clear history? Saved plans are kept.'))){
    recent.length=0;persist('history',recent);drawBook(false);
  }
};
$('undo').onclick=()=>travel(undoStack,redoStack);
$('redo').onclick=()=>travel(redoStack,undoStack);
$('blank').onclick=async()=>{
  if(!ready()||!await askUser(tr('将全部主体和通用选项设为不指定，并清空手改段落和补充要求？可撤销。','Clear all subjects, settings, edits and notes? You can undo this.')))return;
  closeAnyCombo();
  for(const k of Object.keys(state))state[k]=0;
  notes.clear();manualByTab.clear();extra='';overrides={};
  refresh();
};
$('outputMode').onchange=()=>{
  if(!ready()){$('outputMode').value=outputMode;return;}
  const old=outputLang();
  notes.set(notesKey(),extra);
  outputMode=$('outputMode').value;
  if(old!==outputLang()){
    manualByTab.clear();overrides={};extra=notes.get(notesKey())||'';
    notify(tr('已切换输出语言，未翻译手写内容。可撤销。','Output switched. Manual text is not translated. Undo is available.'));
  }
  refresh();
};
$('optimize').onchange=async()=>{
  const next=$('optimize').checked;
  if(!ready()||(Object.keys(overrides).length&&!await askUser(tr('更改优化模式会重新生成当前手改段落，继续吗？','Regenerate edited sections using the new settings?')))){
    $('optimize').checked=optimize;return;
  }
  optimize=next;overrides={};refresh();
};
function startWorkspace(){
  const saved=readLocal('draft',null);
  const restored=restore(saved);
  if(!restored)applyLanguage(lang);
  baseline=JSON.stringify(snapshot());tracking=true;
  const pending=readLocal('pending',null);
  if(pending&&pending.tab===activeTab&&pending.language===outputLang()){
    const index=generateSections().findIndex(([title])=>title===pending.title);
    if(index>=0&&typeof pending.text==='string'){
      draft=index;previewOpen=true;updatePreview();renderPaper();
      $('paper').querySelector('textarea').value=pending.text;
    }
  }
  updateTools();
  $('draftStatus').textContent=sessionOnly?tr('仅本次会话','Session only'):
    restored?tr('已恢复草稿','Draft restored'):tr('自动保存','Autosave');
}

// Store custom term IDs rather than mutable indexes.
const starred=new Set(readList('stars'));
const starKey=r=>JSON.stringify([r.key,getCustomInfo(r.key,r.index)?.id??fields[r.key][r.index][0]]);
let onlyStars=false;
$('stars').onclick=()=>{
  onlyStars=!onlyStars;
  displayMatches();
};
function addStar(row,r){
  if(!r.index)return;
  const key=starKey(r);
  const star=button('',()=>{
    if(starred.has(key))starred.delete(key);else starred.add(key);
    persist('stars',[...starred]);
    if(onlyStars)displayMatches();else sync();
  },'flat star');
  function sync(){
    const yes=starred.has(key);
    star.textContent=yes?'★':'☆';
    star.setAttribute('aria-pressed',String(yes));
    star.title=yes?tr('取消收藏','Unstar'):tr('收藏词条','Star term');
    star.setAttribute('aria-label',star.title+' '+r.text);
  }
  sync();row.append(star);
}
document.addEventListener('keydown',e=>{
  if(!(e.metaKey||e.ctrlKey)||e.isComposing||e.altKey||e.target.closest('input,textarea,select,dialog'))return;
  const key=e.key.toLowerCase();
  if(key==='z'||key==='y'){
    e.preventDefault();$(key==='y'||e.shiftKey?'redo':'undo').click();
  }
});
