const fs=require('fs'),assert=require('assert/strict');
const html=fs.readFileSync('portrait_prompt.html','utf8'), script=html.split('<script>')[1].split('</script>')[0];
const ids={},els=[];
class Element{
 constructor(tag){this.tag=tag;els.push(this);this.classList={toggle(){},add(){},remove(){}};this.dataset={};this.style={};this.attributes={};this.children=[];this.className='';this.childNodes=[{}];this.value='';this.textContent='';this.scrollTop=0}
 set id(n){ids[n]=this;this._id=n}get id(){return this._id}
 append(...items){this.children.push(...items);for(const el of items)if(typeof el==='object')el.parent=this}
 replaceChildren(...items){this.children=[];this.append(...items)}
 querySelector(tag){for(const c of this.children)if(c.tag===tag)return c;for(const c of this.children)if(c.querySelector){let r=c.querySelector(tag);if(r)return r}}
 closest(tag){let el=this;while(el&&el.tag!==tag)el=el.parent;return el}
 setAttribute(k,v){this.attributes[k]=v}select(){}focus(){}remove(){}scrollIntoView(){}close(){this.open=false}showModal(){this.open=true;if(this.className==="confirm"){this.returnValue="yes";this.onclose()}}
 click(){this.onclick?.()}
}
for(const id of html.split('<script>')[0].matchAll(/\bid="([^"]+)"/g)){let e=new Element('div');e.id=id[1]}
const document={documentElement:{},getElementById:id=>ids[id],createElement:t=>new Element(t),addEventListener(){},querySelectorAll:q=>els.filter(el=>el.className.split(' ').includes(q.slice(1))),body:new Element('body')};
// Run the generated standalone script against a minimal in-memory DOM.
const saved=new Map(),localStorage={getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)};
const setTimeout=()=>0;
async function suite(){
  await boot;
  assert(vocabReady);
  const ix=(k,v)=>{const i=fields[k].findIndex(x=>x[0]===v);assert(i>0,v);return i};
  switchTab('scenery');
  await changeMany({type:ix('type','国风水墨'),scenery_type:1});
  $('outputMode').value='en';$('outputMode').onchange();
  assert.equal(lang,'zh');
  assert.match(promptText(),/ink-wash/);
  assert.doesNotMatch(promptText(),/skin tones|digital detail|50mm|[一-龥]/);
  assert.equal(checkPlan().changes.length,4);
  const artText=promptText();
  $('optimize').checked=false;await $('optimize').onchange();
  assert.match(promptText(),/50mm/);
  assert.doesNotMatch(promptText(),/skin tones/);
  $('undo').onclick();assert.equal(promptText(),artText);
  $('redo').onclick();assert.match(promptText(),/50mm/);
  $('undo').onclick();
  await $('blank').onclick();assert.equal(promptText(),'');
  $('undo').onclick();assert.equal(promptText(),artText);
  $('planName').value='Water';$('pin').onclick();
  switchTab('animal');await change('animal_species',1);
  assert.doesNotMatch(promptText(),/Scenery Subject/);
  await addCustomOption('animal_species','zh','小熊测试');
  assert(!promptText().includes('小熊测试'));
  assert(checkPlan().changes.some(x=>x.key==='animal_species'));
  $('outputMode').value='zh';$('outputMode').onchange();
  assert(promptText().includes('小熊测试'));
  $('extra').value='待恢复';$('extra').oninput();
  overrides[generateSections()[0][0]]='手改';refresh();
  const before=promptText(),snap=readLocal('draft',null);
  assert(before.includes('待恢复')&&before.includes('手改'));
  switchLanguage('en');assert(!promptText().includes('手改'));
  restore(snap);assert.equal(promptText(),before);
  restore(favorites[0].data);assert.equal(promptText(),artText);
  for(let i=0;i<60;i++){
    $('extra').value='iteration '+i;$('extra').oninput();recordUse(capture());
  }
  assert.equal(recent.length,50);
  assert.equal(recent[0].data.notes['en/scenery'],'iteration 59');
  restore(snap);await deleteCustomOption('animal_species',state.animal_species);
  restore(snap);assert.equal(state.animal_species,0);
  await $('blank').onclick();switchTab('person');
  await changeMany({time:ix('time','午夜'),light:ix('light','正午硬光'),gaze:ix('gaze','轻闭双眼'),iris:1});
  assert.equal(checkPlan().effective.light,0);assert.equal(checkPlan().effective.iris,0);
  for(const subject of SUBJECT_TABS){
    switchTab(subject.id);
    for(const locale of ['en','zh']){
      outputMode=locale;
      for(const d of allFieldDefs){
        if(d.tab&&d.tab!==activeTab)continue;
        const prev=state[d.key];
        for(let i=1;i<fields[d.key].length;i++){
          state[d.key]=i;
          const text=promptText();
          assert(!text.includes('undefined'),d.key+' '+i);
          if(locale==='en')assert(!/[一-龥]/.test(text),d.key+' '+i);
        }
        state[d.key]=prev;
      }
    }
  }
  console.log('Workspace, rules, language and vocabulary checks passed.');
}
eval(script.replace('(async () => {\n  await loadCustomVocab();','const boot=(async () => {\n  await loadCustomVocab();')+'\n('+suite.toString()+')().catch(e=>{console.error(e);process.exitCode=1})');
