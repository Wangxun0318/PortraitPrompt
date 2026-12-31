// Derive a render plan without changing the visible selections.
const tr = (zh,en) => lang==='zh'?zh:en;
let outputMode='auto', optimize=true;
const outputLang=()=>outputMode==='auto'?lang:outputMode;
const outputString=k=>UI[outputLang()][k];
function checkPlan(){
  const effective={...state}, changes=[];
  const include=k=>!fieldTabMap[k]||fieldTabMap[k]===activeTab;
  const flag=(key,reason,omit=false,always=false)=>{
    if(!effective[key]||!include(key))return;
    const applied=always||(omit&&optimize);
    changes.push({key,reason,action:applied?(omit?'omit':'adapt'):'review'});
    if(omit&&applied)effective[key]=0;
  };
  const omit=(keys,reason,always=false)=>keys.forEach(k=>flag(k,reason,true,always));
  for(const k of Object.keys(state)){
    if(!include(k))effective[k]=0;
    else if(state[k]&&!getOptionLabel(k,state[k],outputLang()))
      omit([k],tr('缺少目标语言词条，输出按不指定处理','No translation. Omitted from output.'),true);
  }
  const raw=k=>effective[k]?zhRaw(k):'';
  const style=raw('type'), crop=raw('crop');
  const art=style&&effective.type>=artStart;
  if(art){
    const reason=tr('绘画与手作风格不默认套用摄影参数','Camera settings can dilute this art style.');
    omit(['lens','aperture'].filter(k=>!isCustom(k,state[k])),reason);
    if(raw('grade')==='中性写实')omit(['grade'],reason);
    if(raw('texture')==='数码高清')omit(['texture'],reason);
    if(['国风水墨','黑白漫画','铅笔素描','炭笔速写','钢笔线稿'].includes(style)&&/彩色|高饱和|霓虹|马卡龙/.test(raw('grade')))
      flag('grade',tr('请确认是否需要彩色处理','Check the color treatment for this style.'));
    if(raw('detail')&&/毛孔|皮肤纹理/.test(raw('detail')))omit(['detail'],tr('写实皮肤细节可能削弱画风','Realistic skin may dilute the style.'));
  }
  if(/^(人文黑白|黑色电影)$/.test(style)&&/高饱和|彩色|马卡龙/.test(raw('grade')))
    flag('grade',tr('黑白影调与彩色调色并用','Color grading with monochrome styling.'));
  if(/^(深夜|午夜|凌晨两点|入夜)$/.test(raw('time'))&&/正午|清晨|黄昏/.test(raw('light')))
    omit(['light'],tr('保留夜间时段，避免日光冲突','Keep nighttime rather than daylight.'));
  if(activeTab==='person'){
    const outside=tr('当前景别无法完整呈现','Outside the selected framing.');
    if(['面部特写','眼部大特写'].includes(crop))
      omit(['hair','color','wind','top_wear','bottom_wear','hat','jewelry','props','leg_pose','hand'],outside,true);
    if(['腰部以上','胸部以上','锁骨以上','头肩特写'].includes(crop))
      omit(['bottom_wear','leg_pose'],outside);
    if(crop&&!['全身','环境远景','大远景','开阔全景','中远景'].includes(crop))omit(['shoes'],outside,true);
    if(hiddenHand(state))omit(['hand'],outside,true);
    if(raw('gaze')==='轻闭双眼')omit(['iris'],tr('闭眼时看不到虹膜','Iris hidden by closed eyes.'),true);
    if(raw('hand')==='扶帽 · 无帽时拨发'&&(!effective.hat||raw('hat')==='不戴帽子'))
      flag('hand',tr('没有帽子，改为拨发','No hat selected. Tuck hair instead.'),false,true);
  }else{
    if(/人像|肖像/.test(style))flag('type',tr('将人像措辞改为通用描述','Adapt portrait wording to the subject.'),false,true);
    if(activeTab!=='animal'&&/近眼|双眼|睫毛|嘴唇|发丝|手部|饰品/.test(raw('focus')))
      flag('focus',tr('改为主体细节对焦','Focus on subject detail instead.'),false,true);
    if(effective.pos&&placementConflict())flag('obj_placement',tr('优先保留构图位置，省略重复方位','Framing takes priority over placement.'),false,true);
  }
  return {effective,changes};
}
function showChecks(){
  const rows=checkPlan().changes, panel=$('reviewList');
  $('review').hidden=!rows.length;
  $('reviewCount').textContent=tr('构图与提示词检查','Prompt checks')+' · '+rows.length;
  $('optimize').checked=optimize;
  $('optLabel').textContent=tr('自动优化冲突项','Optimize conflicting choices');
  panel.replaceChildren();
  for(const {key,action,reason} of rows){
    const label={omit:tr('已略去','Omitted'),adapt:tr('已调整','Adapted'),review:tr('请检查','Review')}[action];
    const b=button(label+' · '+fieldLabel(key,fieldZhNames[key])+' — '+reason,()=>{
      const input=combos[key].input;
      input.closest('details').open=true;
      input.scrollIntoView({block:'center'});
      input.focus({preventScroll:true});
    },'issue');
    panel.append(b);
  }
}

function nightScene(){
  return ['暮色','日落蓝调时刻','入夜','深夜','午夜','凌晨两点'].includes(zhRaw('time')) ||
    ['星空','银河','满月'].includes(zhRaw('weather'));
}
