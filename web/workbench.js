'use strict';
// 页面仅保留当前图组；设置确认与开始分析是两个独立的操作。
const $ = id => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };
const click = (id, fn) => { $(id).onclick = fn; };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon = key => '<svg class="icon" aria-hidden="true"><use href="icons.svg#'+key+'"></use></svg>';
const pad = n => String(n).padStart(2, '0');
const num = n => +Number(n).toFixed(3);
const local = d => new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,19);
const canvas=$('scene'), ctx=canvas.getContext('2d');
const PREF='sentinel03.settings.v1';
let info,params,frames=[],at=0,confirmed=false,busy=false,job=0,playing=0,timer,status='';
let selection = 0, image = null, shown = null;
for (const i of document.querySelectorAll('[data-icon]')) i.outerHTML=icon(i.dataset.icon);
function toast(msg) {
  clearTimeout(timer); text('toast',msg); $('toast').hidden=false;
  timer=setTimeout(() => $('toast').hidden=true,4200);
}
function store(key, value) { try { localStorage.setItem(key,value); } catch {} }
function read(key) { try { return localStorage.getItem(key); } catch { return null; } }
function button(id, glyph, label, iconOnly=false) {
  const b=$(id);
  b.innerHTML=icon(glyph)+(iconOnly?'':esc(label));
  b.setAttribute('aria-label',label); b.title=label;
}
window.addEventListener('resize',()=>requestAnimationFrame(reveal));
async function api(path, data){
  const options=data===undefined?{}:{method:'POST',headers:{'X-Sentinel':'1'},body:data instanceof Blob?data:JSON.stringify(data)};
  const res=await fetch('/api/'+path,options);
  const obj=await res.json();
  if(!res.ok)throw Error(obj.error||'请求失败，请检查本机服务。');
  return obj;
}
function defaults(){
  return {camera:'',interval:info.interval,dwell:10,stamp:local(new Date())};
}
function preferences(){
  const p=defaults();
  try{
    const v=JSON.parse(read(PREF))||{};
    if(typeof v.camera==='string'&&v.camera.length<=48)p.camera=v.camera.trim();
    if(Number.isFinite(v.dwell)&&v.dwell>=.5&&v.dwell<=3600)p.dwell=v.dwell;
    if(Number.isFinite(v.interval)&&v.interval>=.1&&v.interval<=5)p.interval=v.interval;
  }catch{}
  return p;
}
function stamp(i){
  const d=new Date(new Date(params.stamp).getTime()+Math.round(i*params.interval*1000));
  return local(d).replace('T',' ')+(d.getMilliseconds()?'.'+String(d.getMilliseconds()).padStart(3,'0'):'');
}
// 图片来源只与当前图组绑定，不用上组的声明替下一组作确认。
const sources={ai:'AI 生成合成',own:'经同意自摄',public:'授权公开图'};
let provenance={type:'',license:''}, presetStamp=false;
const source=()=>[sources[provenance.type],provenance.license].filter(Boolean).join(' · ');
function sourceForm(){
  const hasBatch=frames.length>0;
  const isPublic=hasBatch&&$('material').value==='public';
  $('sourceFields').hidden=!hasBatch;$('material').required=hasBatch;
  $('licenseField').hidden=!isPublic;$('dataset').required=isPublic;
  $('dataset').setCustomValidity('');
}
$('material').onchange=sourceForm;
$('dataset').oninput=()=>$('dataset').setCustomValidity('');
const pct = v => Number.isFinite(v)?(100*v).toFixed(1)+'%':'—';
const basis = b => b.evidence==='model'?'专项模型命中':b.evidence==='assisted'?'姿态辅助命中':b.evidence==='pose'?'姿态证据命中':b.fallScore==null?'仅检出人体':'未达到观察条件';
const timecode = sec => pad(Math.floor(sec/60))+':'+pad(Math.floor(sec%60))+(sec%1?'.'+Math.round(sec%1*10):'');
const shortSec = i => num(i*params.interval);
function hint(){
  if(!frames.length)return '';
  if(frames.length===1)return '单张图可看倒地分，但无法判断持续时间。请使用同一机位的连续静态图。';
  if(!confirmed)return '请先核对摄像头位置、首张时间与采样间隔。';
  const span=shortSec(frames.length-1);
  return span<params.dwell?'图组覆盖 '+span+' 秒，短于 '+params.dwell+' 秒的持续阈值。本组只显示逐张结果。':'';
}
const keys=['camera','interval','dwell','stamp'];
function describe(){
  const n=frames.length,step=+$('interval').value,dwell=+$('dwell').value;
  const msg=n?'按文件名排序：'+frames[0].name+(n>1?' → '+frames[n-1].name:'')+'（共 '+n+' 张）。':'';
  const min=Math.ceil(dwell/step);
  text('groupInfo',msg+(step>=.1&&step<=5&&dwell>=.5&&dwell<=3600?
    (n?'本组覆盖 '+num((n-1)*step)+' 秒。':'')+'持续达到阈值至少需要 '+(min+1)+' 张连续命中。':''));
}
function fillSettings(values){
  for(const k of keys)$(k).value=values[k];
  $('camera').setCustomValidity('');describe();
}
function settings(){
  if(!params||busy)return;
  pause();fillSettings(params);
  $('material').value=provenance.type;$('dataset').value=provenance.license;sourceForm();
  $('config').showModal();$('camera').focus();
}
for(const key of ['configure','settings','threshold'])click(key,settings);
$('setup').oninput=()=>{$('camera').setCustomValidity('');describe();};
click('restore',()=>{$('interval').value=info.interval;$('dwell').value=10;describe();});
$('setup').onsubmit=e=>{
  e.preventDefault();
  const p={camera:$('camera').value.trim(),interval:+$('interval').value,dwell:+$('dwell').value,stamp:$('stamp').value};
  if(!p.camera){
    $('camera').setCustomValidity('请填写摄像头位置。');$('camera').reportValidity();return;
  }
  const type=$('material').value,license=type==='public'?$('dataset').value.trim():'';
  if(type==='public'&&!license){
    $('dataset').setCustomValidity('请填写数据集名称与许可证。');$('dataset').reportValidity();return;
  }
  $('config').close();
  if(confirmed&&keys.every(k=>params[k]===p[k])){
    provenance={type,license};render();return;
  }
  provenance={type,license};presetStamp=!frames.length;
  pause();params=p;confirmed=!!frames.length;
  store(PREF,JSON.stringify({...params,stamp:undefined}));
  frames.forEach(f=>f.r=null);selection=0;status=confirmed?'待分析':'';
  render();
};

// 只解码所选原图；切换图片时清空旧画面，避免给错误帧保存截图。
function display(){
  const f=frames[at];
  if(shown===f)return;
  shown=f;image=null;canvas.hidden=true;$('backdrop').hidden=true;
  $('empty').hidden=!!f;document.querySelector('.hud').hidden=!f;
  if(!f){ $('backdrop').removeAttribute('src');return; }
  const im=new Image();
  im.onload=()=>{
    if(shown!==f)return;
    image=im;$('backdrop').src=f.url;$('backdrop').hidden=false;
    paint();updateControls();
  };
  im.onerror=()=>{if(shown===f)toast('当前图片解码失败，请重新导入。');};
  im.src=f.url;
}
function paint(){
  const f=frames[at];
  if(!image||shown!==f)return;
  const m=Math.min(1800/image.width,1200/image.height,Math.max(1,980/image.width));
  canvas.width=Math.max(1,Math.round(image.width*m));canvas.height=Math.max(1,Math.round(image.height*m));
  const w=canvas.width,h=canvas.height;
  ctx.drawImage(image,0,0,w,h);canvas.hidden=false;
  if(!$('show').checked)return;
  const boxes=f.r?.boxes||[];
  const unit=Math.max(1,Math.min(w,h)/420);
  boxes.forEach((b,i)=>{
    const x=b.box[0]*w,y=b.box[1]*h,endX=b.box[2]*w,endY=b.box[3]*h;
    const color=b.hot?'#ff774a':b.candidate?'#ffbe49':'#38dfba';
    const side=Math.min(13*unit,(endX-x)/3,(endY-y)/3);
    ctx.save();ctx.strokeStyle=color;ctx.lineWidth=unit;
    ctx.strokeRect(x,y,endX-x,endY-y);ctx.lineWidth=2.5*unit;
    for(const [cx,cy,dx,dy] of [[x,y,1,1],[endX,y,-1,1],[x,endY,1,-1],[endX,endY,-1,-1]]){
      ctx.beginPath();ctx.moveTo(cx+dx*side,cy);ctx.lineTo(cx,cy);ctx.lineTo(cx,cy+dy*side);ctx.stroke();
    }
    const label=(boxes.length>1?'#'+(i+1)+'  ':'')+b.label+'  ·  倒地分 '+pct(b.fallScore);
    ctx.font='600 '+Math.round(11*unit)+'px "Microsoft YaHei UI",sans-serif';
    const tw=Math.min(w,ctx.measureText(label).width+14*unit),th=21*unit;
    const left=Math.max(0,Math.min(x,w-tw)),top=y>=th?y-th:y;
    ctx.fillStyle=color;ctx.beginPath();ctx.roundRect(left,top,tw,th,3*unit);ctx.fill();
    ctx.fillStyle='#112030';ctx.textBaseline='middle';
    ctx.fillText(label,left+7*unit,top+th/2,Math.max(1,tw-14*unit));ctx.restore();
  });
}
function snapshot(){
  if(!image||shown!==frames[at])throw Error('请等待当前图片加载。');
  const out=document.createElement('canvas');
  out.width=Math.max(canvas.width,840);out.height=canvas.height+70;
  const g=out.getContext('2d');g.fillStyle='#101827';g.fillRect(0,0,out.width,out.height);
  g.drawImage(canvas,(out.width-canvas.width)/2,0);
  g.font='16px Microsoft YaHei';g.fillStyle='#fff';
  const r=frames[at].r;
  g.fillText('位置：'+params.camera,16,out.height-42,out.width-32);
  g.fillStyle=r?.alarm?'#ffb998':'#d2dff3';
  g.fillText(stamp(at)+'    /    '+sources[provenance.type]+'    /    '+(r?'持续 '+r.duration+' 秒 · 阈值 '+params.dwell+' 秒    /    '+(r.alarm?'待人工复核':'未触发提示'):'未分析')+'    /    仅供人工核对',16,out.height-15,out.width-32);
  return out;
}
function pause(){
  clearInterval(playing);playing=0;button('play','player-play','播放序列',true);
}
function autoplay(){
  if(playing){pause();return;}
  if(frames.length<2||busy)return;
  if(at===frames.length-1)pick(0);
  button('play','player-pause','暂停播放',true);
  playing=setInterval(()=>{pick(at+1);if(at>=frames.length-1)pause();},1100);
}
function pick(i,manual=false){
  if(manual)pause();
  at=Math.max(0,Math.min(i,frames.length-1));
  // 多人物框时默认展示持续最久的候选（待核帧即提示框），其余框可手动点选
  const bs=frames[at]?.r?.boxes||[];
  let best=0,bestD=-1;
  bs.forEach((b,k)=>{if(b.candidate&&b.duration>bestD){bestD=b.duration;best=k;}});
  selection=best;
  render();
}
click('play',autoplay);
click('back',()=>pick(at-1,true));click('next',()=>pick(at+1,true));
$('seek').oninput=()=>pick(+$('seek').value,true);
$('show').onchange=paint;
function zoom(){
  const on=$('viewer').classList.toggle('expanded');
  document.body.classList.toggle('locked',on);
  button('expand',on?'minimize':'maximize',on?'退出放大':'放大查看',true);
  if(on)$('expand').focus();
}
click('expand',zoom);
document.addEventListener('keydown',e=>{
  if(document.querySelector('dialog[open]')||e.ctrlKey||e.altKey||e.metaKey)return;
  if(e.key==='Escape'&&$('viewer').classList.contains('expanded')){zoom();return;}
  if(/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||busy)return;
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();pick(at+(e.key==='ArrowLeft'?-1:1),true);}
  if(e.code==='Space'&&e.target===document.body){e.preventDefault();autoplay();}
});
function strip(){
  $('film').innerHTML=frames.map((f,i)=>'<button class="thumb" data-index="'+i+'"><img alt="" loading="lazy" src="'+esc(f.url)+'"><span class="index">'+pad(i+1)+'</span><span class="flag"></span></button>').join('');
}
$('film').onclick=e=>{const tile=e.target.closest('.thumb');if(tile&&!busy)pick(+tile.dataset.index,true);};
function reveal(){
  const list=$('film'),btn=list.children[at];if(!btn||btn.hidden)return;
  const row=btn.getBoundingClientRect(),port=list.getBoundingClientRect();
  if(row.left<port.left)list.scrollLeft+=row.left-port.left-4;
  if(row.right>port.right)list.scrollLeft+=row.right-port.right+4;
  if(row.top<port.top)list.scrollTop+=row.top-port.top-4;
  if(row.bottom>port.bottom)list.scrollTop+=row.bottom-port.bottom+4;
}
function drawStrip(){
  let count=0;
  for(const b of $('film').children){
    const i=+b.dataset.index,f=frames[i],r=f.r;
    count++;
    b.setAttribute('aria-current',String(i===at));
    b.dataset.state=r?.alarm?'alert':r?.candidates?'watch':r?'normal':'none';
    const state=r?.alarm?'待复核':r?.candidates?'观察中':r?'未触发':'待分析';
    const label='第 '+(i+1)+' 张，'+state+(r?'，持续 '+r.duration+' 秒':'');
    b.title=label;b.setAttribute('aria-label',label);
    b.querySelector('.flag').textContent=r?.alarm?'!':r?.candidates?'•':'';
  }
  $('noFrames').hidden=count!==0;
  $('film').hidden=!count;
  text('seqinfo',frames.length?frames.length+' 张 · 间隔 '+params.interval+' 秒':'');
  text('progress',status);
  reveal();
}


function drawResult(r){
  const boxes=r?.boxes||[];
  if(selection>=boxes.length)selection=0;
  const b=boxes[selection],score=b?.fallScore;
  const stage=r?.alarm?'alert':r?.candidates?'watch':r?'normal':'none';
  document.querySelector('.result').dataset.state=stage;
  text('verdict',!r?(busy?'正在分析':frames.length?'等待分析':'等待导入'):
       r.alarm?'请人工复核':r.candidates?'持续观察中':boxes.length?'未触发提示':'未检出人体');
  text('basis',b?basis(b):r?'当前图片未检出可用人体框':busy?'本机正在处理图组':frames.length?'点击「开始分析」':'选择同一机位的静态图');
  text('pose',b?'辅助姿态：'+b.poseLabel:r?'当前帧不计时':info.caption);
  $('score').innerHTML=Number.isFinite(score)?(score*100).toFixed(1)+'<small>%</small>':'—';
  text('scoreLabel',boxes.length>1?'#'+(selection+1)+' 倒地分':'倒地分');
  $('gauge').setAttribute('stroke-dasharray',(Number.isFinite(score)?score*100:0)+' 100');
  $('people').hidden=boxes.length<2;
  $('people').innerHTML=boxes.length>1?boxes.map((v,i)=>'<button data-box="'+i+'" aria-pressed="'+(i===selection)+'">#'+(i+1)+' '+pct(v.fallScore)+'</button>').join(''):'';
  text('duration',r?r.duration:'—');
  text('target','/ '+params.dwell+' 秒');
  $('meterFill').style.width=Math.min(100,100*(r?.duration||0)/params.dwell)+'%';
  text('ms',r?r.ms+' ms':'');
  text('count',r?boxes.length:'—');text('observed',r?r.candidates:'—');
  text('thresholdText','阈值 '+params.dwell+'s');
  text('engine',r?.engine||'D-FINE Nano + RTMPose-t');
}
$('people').onclick=e=>{
  const btn=e.target.closest('[data-box]');if(!btn)return;
  selection=+btn.dataset.box;drawResult(frames[at]?.r);
  $('people').children[selection]?.focus({preventScroll:true});
};
function drawChart(){
  const complete=frames.filter(f=>!!f.r);
  const values=complete.map(f=>f.r.duration);
  const n=frames.length, max=Math.max(params.dwell,...values), total=Math.max(n-1,1);
  const X=i=>32+298*i/total, Y=v=>106-89*v/max;
  text('spanInfo',n?'图组时长 '+shortSec(n-1)+' 秒':'暂无图组');
  const hits=frames.filter(f=>f.r?.alarm).length;
  $('jump').disabled=busy||!hits;
  $('jump').innerHTML=hits?'定位待核帧 '+icon('arrow-right'):'';
  $('jump').hidden=!hits;
  const box=$('chart');
  if(!values.length){
    box.innerHTML='<div class="chartEmpty">'+icon('chart-line')+'<span>'+(busy?'正在计算持续时间':'分析后查看持续时间变化')+'</span></div>';return;
  }
  const points=values.map((v,i)=>X(i)+','+Y(v)).join(' ');
  const labels=Array.from(new Set(Array.from({length:Math.min(n,5)},(_,i)=>Math.round(i*(n-1)/(Math.min(n,5)-1||1)))));
  let svg='<svg viewBox="0 0 350 134" role="img" aria-label="持续秒数随采样时间变化，最高 '+Math.max(...values)+' 秒"><defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--accent)" stop-opacity=".22"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".015"/></linearGradient></defs>';
  for(const v of [0,max/2,max]){
    const y=Y(v);
    svg+='<path class="guide" d="M32 '+y+'H330"/><text x="24" y="'+(y+3)+'" text-anchor="end">'+num(v)+'</text>';
  }
  for(const i of labels)svg+='<text text-anchor="middle" x="'+X(i)+'" y="126">'+shortSec(i)+'s</text>';
  svg+='<path class="limit" d="M32 '+Y(params.dwell)+'H330"/>';
  svg+='<polygon fill="url(#area)" points="32,106 '+points+' '+X(values.length-1)+',106"/><polyline class="line" fill="none" points="'+points+'"/>';
  if(at<values.length)svg+='<path class="cursor" d="M'+X(at)+' '+Y(values[at])+'V106"/>';
  svg+=values.map((v,i)=>'<circle cx="'+X(i)+'" cy="'+Y(v)+'" r="'+(at===i?5:n>35?1.3:3.2)+'" class="'+(frames[i].r.alarm?'hit':'point')+(i===at?' selected':'')+'"><title>第 '+(i+1)+' 张 · 持续 '+v+' 秒</title></circle>').join('');
  box.innerHTML=svg+'</svg>';
}
$('chart').onclick=e=>{
  const svg=$('chart').querySelector('svg');if(!svg||busy||!svg.hasAttribute('viewBox'))return;
  const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  const i=Math.max(0,Math.min(frames.length-1,Math.round((p.x-32)/298*(frames.length-1))));
  if(frames[i]?.r){pick(i,true);}
};
click('jump',()=>{
  let i=frames.findIndex((f,j)=>j>at&&f.r?.alarm);
  if(i<0)i=frames.findIndex(f=>f.r?.alarm);
  if(i>=0)pick(i,true);
});
function updateControls(){
  const n=frames.length,f=frames[at],done=!!f?.r;
  $('run').disabled=!f;
  button('run',!confirmed?'settings':busy?'player-stop':done?'refresh':'player-play',
    !confirmed?'核对设置':busy?'停止分析':done?'重新分析':'开始分析');
  $('review').disabled=!done||!image||busy;
  $('csv').disabled=busy||!frames.some(f=>f.r);
  for(const key of ['settings','threshold','import','choose'])$(key).disabled=busy;
  $('clear').disabled=!n||busy;
  $('save').disabled=!image||!confirmed||busy;
  $('show').disabled=!n;
  $('expand').disabled=!n&&!$('viewer').classList.contains('expanded');
  $('play').disabled=$('seek').disabled=n<2||busy;
  $('back').disabled=!n||at===0||busy;$('next').disabled=at>=n-1||busy;
  $('seek').max=Math.max(n-1,1);$('seek').value=at;
  $('seek').style.setProperty('--seek',100*at/Math.max(n-1,1)+'%');
  $('seek').setAttribute('aria-valuetext','第 '+(at+1)+' 张');
}
function render(){
  if(!params)return;
  const n=frames.length,f=frames[at];
  document.body.classList.toggle('idle',!n);
  display();updateControls();
  text('summarySite',params.camera||'待填写');
  text('summaryDwell',params.dwell);text('summaryStep',params.interval+' 秒');
  text('summaryMin',(Math.ceil(params.dwell/params.interval)+1)+' 张');
  text('site',confirmed?params.camera:'待确认位置');text('when',f&&confirmed?stamp(at):'');
  text('number',n?pad(at+1)+' / '+pad(n):'');text('origin',sources[provenance.type]||'待核对来源');
  text('elapsed',timecode(shortSec(at)));text('length',timecode(shortSec(Math.max(0,n-1))));
  const message=hint();text('notice',message);$('notice').hidden=!message;
  drawStrip();drawResult(f?.r);drawChart();paint();
}
function cancel(){
  job++;busy=false;pause();
}
async function run(){
  if(!frames.length)return;
  if(!confirmed)return settings();
  if(busy){cancel();status='已停止';render();return;}
  pause();busy=true;
  const index=++job;
  frames.forEach(f=>f.r=null);
  status='分析中…';pick(0);
  try{
    const {id:sid}=await api('new',params);
    for(const [i,f] of frames.entries()){
      if(index!==job)return;
      status='分析中 '+(i+1)+' / '+frames.length;text('progress',status);
      const data=f.blob;
      const r=await api('frame/'+sid+'/'+i,data);
      if(index!==job)return;
      f.r=r;pick(i);
    }
    const count=frames.filter(f=>f.r.alarm).length;
    status=count?'分析完成 · '+count+' 张待核':'分析完成 · 无待核帧';
    const first=frames.findIndex(f=>f.r.alarm);
    pick(first<0?frames.length-1:first);
  }catch(e){
    if(index===job){status='分析未完成';toast(e.message);}
  }finally{if(index===job){busy=false;render();}}
}
function load(list){
  cancel();
  if($('viewer').classList.contains('expanded'))zoom();
  frames.forEach(f=>URL.revokeObjectURL(f.url));
  frames=list;at=0;selection=0;status='';confirmed=false;
  provenance={type:'',license:''};
  if(!presetStamp)params.stamp=local(new Date());
  presetStamp=false;$('show').checked=true;
  strip();render();
}
function upload(files){
  if(!info||busy)return;
  const list=Array.from(files).sort((a,b)=>a.name.localeCompare(b.name,'zh',{numeric:true}));
  if(!list.length)return;
  if(list.length>120||list.some(f=>!f.size||f.size>20*1024**2||!/\.(jpe?g|png|webp)$/i.test(f.name))||list.reduce((s,f)=>s+f.size,0)>300*1024**2)
    return toast('仅限 1–120 张 JPG、PNG、WebP，单张 ≤20 MB，总量 ≤300 MB。');
  load(list.map(blob=>({name:blob.name,blob,url:URL.createObjectURL(blob)})));
  settings();
}
click('run',run);click('clear',()=>load([]));
for(const key of ['import','choose'])click(key,()=>$('files').click());
$('files').onchange=e=>{upload(e.target.files);e.target.value='';};
window.ondragover=e=>{
  e.preventDefault();if(!busy&&!document.querySelector('dialog[open]'))$('stage').classList.add('over');
};
window.ondragleave=e=>{if(!e.relatedTarget)$('stage').classList.remove('over');};
window.ondrop=e=>{
  e.preventDefault();$('stage').classList.remove('over');
  if(!document.querySelector('dialog[open]'))upload(e.dataTransfer.files);
};

function modal(title,html){
  pause();text('dialogTitle',title);$('content').innerHTML=html;
  if(!$('modal').open)$('modal').showModal();
}
document.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
function eventData(){
  const f=frames[at],r=f.r;
  return {camera:params.camera,
    note:source()+' · '+stamp(at)+' · '+r.detail,captured:stamp(at),image:snapshot().toDataURL('image/jpeg',.88)};
}
click('review',()=>{
  const e=eventData();
  modal('人工复核 · '+e.camera+' / '+e.captured,
    '<img class="preview" alt="待复核图片" src="'+e.image+'"><p>'+esc(e.note)+'</p>'+
    '<label>复核说明<textarea id="memo" maxlength="300" placeholder="只记录核对依据，请勿填写个人身份信息"></textarea></label>'+
    '<div class="decisions">'+['确认','误报','证据不足','已处置'].map(v=>'<button>'+v+'</button>').join('')+'</div>');
  const buttons=$('content').querySelectorAll('.decisions button');
  for(const b of buttons)b.onclick=async()=>{
    buttons.forEach(v=>v.disabled=true);
    try{
      await api('record',{...e,label:e.note,note:$('memo').value,result:b.textContent});
      if(b.isConnected)$('modal').close();toast('复核记录已保存至本机');
    }catch(err){toast(err.message);buttons.forEach(v=>v.disabled=false);}
  };
});
click('history',async()=>{
  try{
    const rows=await api('log');
    modal('复核记录 · 最近 200 条',rows.map(x=>'<section class="record"><a target="_blank" rel="noopener" href="/api/photo/'+Number(x.id)+'"><img alt="查看截图" loading="lazy" src="/api/photo/'+Number(x.id)+'"></a><div><b>'+esc(x.result)+' · '+esc(x.camera)+' / '+esc(x.captured)+'</b><p>'+esc(x.label)+'</p>'+esc(x.note)+'</div></section>').join('')||'<p>暂无复核记录。分析后选择「人工复核」可保存截图与判断依据。</p>');
  }catch(e){toast(e.message);}
});
click('help',()=>modal('判定规则与模型',
  '<b>单张图判断姿态，连续图确认时长</b><p>每个人体框单独评分。倒地分达到 50% 时进入观察；30% 至不足 50% 时，还需辅助姿态符合平卧条件。仅检出人体时，倒地分显示为「—」。</p>'+
  '<p>整图未形成候选时，会对 2×2 重叠切片再做一次专项检测；切片候选必须同时得到姿态支持（含斜向平卧的躯干方向校验）才进入观察，用于找回画面中占比较小或被施救者遮挡的倒地者，坐、蹲、系鞋带、下蹲拍照不采纳。</p>'+
  '<p>相邻候选框重叠度达到 0.34，且间隔不超过 5 秒，才能延续计时。图中有多人时，显示各帧最长的持续时间。等待人工复核的帧数不等于独立事件数。</p>'+
  '<b>D-FINE Nano · RTMPose-t · YOLOX-S</b><p>'+esc(info.tips)+'</p><p>专项模型 © Simuletic · CC BY-NC 4.0，仅供非商业研究与评测。图标：Tabler Icons · MIT。</p>'));
function download(name,blob){
  const a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(blob);a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
click('save',()=>snapshot().toBlob(b=>{if(b)download('03-'+pad(at+1)+'.png',b);}));
click('csv',()=>{
  const lines=[['序号','点位','采集时间','来源','提示','明细','指标','耗时ms']];
  frames.forEach((f,i)=>{
    if(!f.r)return;
    const r=f.r;
    const data={...r.metrics,引擎:r.engine,逐框依据:r.boxes.map((b,j)=>({
      框号:j+1,倒地分:b.fallScore??null,辅助姿态:b.poseLabel,依据:basis(b),持续秒:b.duration
    }))};
    lines.push([i+1,params.camera,stamp(i),source(),r.alarm?'是':'否',r.detail,JSON.stringify(data),r.ms]);
  });
  const csv=lines.map(row=>row.map(x=>'"'+String(x).replace(/^[=+@\-\t\r\n]/,"'$&").replaceAll('"','""')+'"').join(',')).join('\r\n');
  download('03-分析结果.csv',new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));
});
(async()=>{
  try{
    info=await api('info');
    if(info.id!=='03')throw Error('当前服务不是 03 模块。');
    params=preferences();text('title',info.title);document.title='天枢 / '+info.title;
    text('status','本机运行');$('status').classList.add('ready');
    load([]);
  }catch(e){text('status','服务异常');text('notice',e.message);$('notice').hidden=false;}
})();
