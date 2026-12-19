'use strict';
const $ = (q,root=document) => root.querySelector(q);
const all = (q,root=document) => [...root.querySelectorAll(q)];
const sample = JSON.parse($('#sample').textContent);
const repositoryURL = 'https://github.com/NUGGETT-in/planb';
for (const link of all('.repo')) link.href=repositoryURL;
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const pinned=matchMedia('(min-width:1024px) and (prefers-reduced-motion:no-preference)');
const frames=all('.step');
const send=$('[data-scene=send]');
const sendCopy=$('.copy',send);
const button=$('.send');
const sendText=$('span',button);
const sendLabel=sendText.textContent;
button.setAttribute('role','img');
button.setAttribute('aria-label',sendLabel);

function showDevice(device,state){
  if(device.dataset.state===state) return;
  device.dataset.state=state;
  $('.percent',device).textContent=state==='fix'?'20%':'50%';
}
function deviceFor(state){
  const device=$('#device').content.firstElementChild.cloneNode(true);
  device.setAttribute('aria-hidden','true');
  showDevice(device,state);
  return device;
}
const phone=deviceFor('hero');
$('.rail').append(phone);
for (const frame of frames) frame.prepend(deviceFor(frame.dataset.scene));
// Each step has an accessible equivalent, including when the visible phone is pinned.
for (const frame of frames){
  const text=document.createElement('span');
  text.className='sr';
  const state=frame.dataset.scene;
  text.textContent=state==='plan'?'Empty lock screen.':
    (state==='hero'?'About to go out. ':state==='fix'?'Delivered. ':'Preview. ')+
    'YourShop. Weekend sale. '+(state==='fix'?'20%':'50%')+' off everything this weekend. Use code WEEKEND.';
  $('.copy',frame).append(text);
}
function measureSend(){
  send.style.setProperty('--copy-h',sendCopy.offsetHeight+'px');
  send.style.setProperty('--offset',sendCopy.offsetHeight-button.offsetHeight/2+'px');
}
function syncStory(){
  const mid=innerHeight/2;
  const active=frames.filter(frame=>frame.getBoundingClientRect().top<=mid).at(-1)||frames[0];
  showDevice(phone,active.dataset.scene);
  const pinnedHere=pinned.matches;
  // Scroll distance after the button reaches the centre, in viewport heights.
  const travel=pinnedHere ? (mid-(sendCopy.offsetHeight-button.offsetHeight/2)-
    (send.getBoundingClientRect().top+parseFloat(getComputedStyle(send).paddingTop)))/innerHeight :
    (innerHeight-button.getBoundingClientRect().top)/innerHeight;
  const progress=reduced.matches?1:Math.min(1,Math.max(0,travel/(pinnedHere ? .82 : .52)));
  send.style.setProperty('--x',(1-progress)*(pinnedHere?10:-20)+'vw');
  send.style.setProperty('--y',(1-progress)*12+'vh');
  send.classList.toggle('paused',reduced.matches||(!pinnedHere && travel>.56));
  const held=pinnedHere && travel>=.83;
  if(held!==send.classList.contains('held')){
    send.classList.toggle('held',held);
    button.setAttribute('aria-label',held ? sendLabel+'. Held by waffled' : sendLabel);
  }
  for(const frame of frames.slice(-2)){
    const panel=$('.receipt',frame).getBoundingClientRect();
    if(panel.top<innerHeight*.98 && panel.bottom>0) frame.classList.add('in-view');
    else if(panel.top>=innerHeight || panel.bottom<0) frame.classList.remove('in-view');
  }
}
let pending=false;
function schedule(){
  if(pending)return;
  pending=true;
  requestAnimationFrame(()=>{pending=false;syncStory()});
}
addEventListener('scroll',schedule,{passive:true});
addEventListener('resize',()=>{measureSend();schedule()});
new ResizeObserver(()=>{measureSend();schedule()}).observe(sendCopy);
pinned.addEventListener('change',schedule);
measureSend();
syncStory();
let useSample=location.protocol==='file:';
async function demoAPI(payload) {
  const path = payload ? '/api/demo/check' : '/api/demo/scenarios';
  if (useSample) {
    if (!payload) return sample['GET ' + path];
    await new Promise(resolve => setTimeout(resolve, 400));
    // Match round 2's sample selection. Label every replay, including unmatched edits.
    const verdict = payload.body.includes('20%') ? 'clean' : 'blocked_findings';
    const response=Object.values(sample).find(item =>
      item.channel===payload.channel && item.verdict===verdict
    );
    if(!response) throw new Error('No saved result for this channel and draft.');
    return response;
  }
  const response = await fetch(path, payload ? {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
  } : {});
  if (!response.ok) {
    const reason = await response.text();
    throw new Error('Request failed (' + response.status + '). ' + (reason.trim().startsWith('<')?'The demo API is unavailable.':reason.slice(0,250)));
  }
  try { return await response.json(); }
  catch (error) { throw new Error('The demo API didn’t return JSON.',{cause:error}); }
}
$('.sample').hidden = !useSample;

const presentation = {
  campaign_named: [24,'Name'],
  subject_present: [22,'Subject line'],
  body_present: [23,'Message'],
  wa_template_chosen: [6,'Template'],
  wa_template_active: [7,'Approval'],
  opt_in_not_bypassed: [8,'Opt-in'],
  dnd_not_bypassed: [9,'DND'],
  fc_not_ignored: [10,'Frequency'],
  unresolved_tokens: [12,'Body tokens'],
  unresolved_tokens_subject: [19,'Title tokens'],
  unrecognised_tokens: [15,'Token names'],
  personalisation_fallback: [13,'Fallback'],
  sms_length: [16,'SMS length'],
  push_title_length: [14,'Push title'],
  whatsapp_length: [18,'WhatsApp'],
  links_resolve: [25,'Links'],
  link_tokens_unresolved: [26,'Link tokens'],
  deeplink_lands_on_content: [27,'Deeplinks'],
  sms_promo_on_trans_route: [11,'SMS route'],
  email_preview_text_present: [21,'Preview'],
  email_subject_length: [17,'Email subject'],
  sms_unicode_cost: [20,'SMS cost'],
  brief_channel_matches: [0,'Channel'],
  brief_segment_matches: [1,'Audience'],
  brief_offer_matches: [2,'Offer'],
  brief_subject_matches: [3,'Subject'],
  brief_copy_matches: [4,'Copy'],
  brief_send_time_matches: [5,'Send time']
};
// Rule order, question groups and descriptions come from the scenarios endpoint.
const labels=[];
let catalog,tiles;
const numberFor=i=>String(i+1).padStart(2,'0');
const tileById=id=>tiles.find(t=>t.dataset.id===id);
function displayPlain(text){
  return sentence(text.replace(/\bwhatsapp\b/gi,'WhatsApp').replace(/\bsms\b/gi,'SMS'));
}
function glyph(id){
  const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
  icon.setAttribute('class','glyph');
  icon.setAttribute('viewBox','0 0 24 24');
  icon.setAttribute('aria-hidden','true');
  const use=document.createElementNS(icon.namespaceURI,'use');
  use.setAttribute('href','#g'+id);
  icon.append(use);
  return icon;
}
function setCatalog({checks,groups}){
  if(!Array.isArray(checks)||checks.length!==28||new Set(checks.map(c=>c.rule_id)).size!==28||
     checks.some(c=>!Object.hasOwn(presentation,c.rule_id)||!c.plain)) throw new Error('The list of 28 checks has changed.');
  if(!Array.isArray(groups)||groups.length!==4||new Set(groups.map(g=>g.group)).size!==4||groups.some(g=>!g.question||g.count!==checks.filter(c=>c.group===g.group).length))
    throw new Error('The check groups are incomplete.');
  catalog=checks;
  const scans=all('.scan');
  for(const grid of scans) grid.replaceChildren();
  tiles=checks.map(({rule_id,group,plain},i)=>{
    const [id,label]=presentation[rule_id];
    labels[i]=label;
    for(const grid of scans){
      const cell=node('i');
      cell.classList.toggle('issue',['brief_offer_matches','brief_copy_matches'].includes(rule_id));
      cell.style.setProperty('--i',i);
      cell.append(glyph(id));
      grid.append(cell);
    }
    const tile=node('button',null,'square');
    Object.assign(tile.dataset,{id:rule_id,n:i,group});
    tile.setAttribute('aria-label',label+'. '+displayPlain(plain));
    tile.append(glyph(id),node('span',label));
    tile.onclick=()=>pick(i);
    tile.onkeydown=e=>moveOnBoard(e,tiles,i);
    return tile;
  });
  $('.big').replaceChildren(...tiles);
  $('.groups').replaceChildren(...groups.map(({group,question,count})=>{
    const btn=node('button',null,'group');
    btn.dataset.group=group;
    btn.append(node('span',sentence(question)),node('code',count+' checks'));
    btn.onclick=()=>pick(checks.findIndex(c=>c.group===group));
    return btn;
  }));
  pick(checks.findIndex(c=>c.rule_id==='brief_offer_matches'));
}
function pick(i,focus=false){
  const {group,plain}=catalog[i];
  for(const btn of all('.group')) btn.setAttribute('aria-pressed',btn.dataset.group===group);
  tiles.forEach((tile,n)=>{
    tile.tabIndex=n===i?0:-1;
    tile.classList.toggle('related',tile.dataset.group===group);
    tile.setAttribute('aria-pressed',n===i);
  });
  $('.explanation').replaceChildren(node('b',numberFor(i)+' · '+labels[i]),node('span',displayPlain(plain)));
  if(focus)tiles[i].focus();
}
function moveOnBoard(e,items,n){
  const cols=getComputedStyle(items[0].parentElement).gridTemplateColumns.split(' ').length;
  const pos={ArrowLeft:n-1,ArrowRight:n+1,ArrowDown:n+cols,ArrowUp:n-cols,Home:0,End:items.length-1}[e.key];
  if(pos===undefined)return;
  e.preventDefault();
  const id=(pos+items.length)%items.length;
  if(items===tiles)pick(id,true);
  else items[id].focus();
}
setCatalog(sample['GET /api/demo/scenarios']);
// Draft state and verdict rendering
const tabs = all('[role=tab]'), input=$('#body'), run=$('#run'), reset=$('#reset'), result=$('#result'), notice=$('#notice');
let scenarios, current;
function clearResult(){
  notice.textContent='';
  result.hidden=true;
  $('.count').textContent=input.value.length + ' / 1,000 characters';
}
function resetDraft(){
  input.value=current.draft.body;
  clearResult();
}
function sentence(str){
  return str ? str[0].toUpperCase()+str.slice(1) : '';
}
function choose(tab){
  current=scenarios.find(s=>s.channel===tab.id);
  for(const item of tabs){
    item.setAttribute('aria-selected',item===tab);
    item.tabIndex=item===tab?0:-1;
  }
  $('#scenario').setAttribute('aria-labelledby',tab.id);
  for(const kind of ['brief','draft']){
    const part=current[kind];
    $('.'+kind+' .subject').textContent=sentence(part.subject);
    $('.'+kind+' .audience').textContent=sentence(part.audience);
  }
  const body=current.brief.body;
  $('#original').replaceChildren();
  body.split(/(20%)/).forEach(text=>{
    $('#original').append(text==='20%'?node('mark',text):document.createTextNode(text));
  });
  resetDraft();
}
function node(tag,text,cls){
  const el=document.createElement(tag);
  if(cls) el.className=cls;
  if(text!=null) el.textContent=text;
  return el;
}
function render(answer){
  const {verdict,findings,not_verified:skipped,duration_ms,checks_run}=answer;
  if(!Array.isArray(findings)||!Array.isArray(skipped)) throw new Error('The results are missing findings or verification details.');
  const n=findings.length;
  const label=n+(n===1?' thing':' things');
  const titles={blocked_findings:label+' to fix before sending',clean:'Good to go',advisory_only:label+' worth a look',incomplete:'Couldn’t check everything'};
  if(!Object.hasOwn(titles,verdict)) throw new Error('Unknown verdict.');
  result.dataset.verdict=verdict;
  mapResult(answer);
  const heading=$('#verdict');
  heading.textContent=titles[verdict];
  const list=$('.findings');
  list.replaceChildren();
  const rank=f=>(f.determinism==='advisory'?10:0)+({critical:0,high:1,medium:2,low:3}[f.severity]??4);
  for(const f of [...findings].sort((a,b)=>rank(a)-rank(b))){
    const e=f.evidence||{}, advisory=f.determinism==='advisory';
    const card=node('article',null,advisory?'advisory':'finding');
    const meta=node('div',null,'meta');
    meta.append(node('b',advisory?'Advisory':sentence(f.severity)+' severity'),node('code',f.rule_id));
    const rect=tileById(f.rule_id);
    if(rect){
      const ref=node('a',String(Number(rect.dataset.n)+1).padStart(2,'0')+' · '+labels[rect.dataset.n],'ref');
      ref.href='#all-checks';
      ref.onclick=()=>pick(Number(rect.dataset.n),true);
      meta.prepend(ref);
    }
    card.append(meta,messageLine(f.message));
    const values=node('div',null,'evidence');
    for(const [key,value] of [['The brief',e.brief_says],['The draft',e.campaign_says]]){
      if(value==null) continue;
      const box=node('div');
      box.append(node('span',key),node('strong',/^\d+(?:\.\d+)?%$/.test(value)?value+' off':value));
      values.append(box);
    }
    if(values.children.length)card.append(values);
    if(f.fix_in){
      const path=f.fix_in.split('›').map(part=>sentence(part.trim())).join(' › ');
      card.append(node('code','Fix it in: '+path));
    }
    list.append(card);
  }
  const details=$('.skipped',result);
  details.hidden=!skipped.length;
  $('p',details).textContent=skipped.length+(skipped.length===1?' check':' checks')+' waffled couldn’t verify';
  const replay=$('#replay');
  replay.hidden=!useSample;
  const fixed=answer.verdict==='clean';
  const recorded=fixed?current.brief.body:current.draft.body;
  replay.textContent=(recorded===input.value?'Saved result':'No saved result for this edit. Your changes weren’t checked. Showing the saved result')+' for the '+(fixed?'approved message with 20% off.':'original draft with 50% off.');
  const reasons=$('dl',details);
  reasons.replaceChildren();
  for(const item of skipped)reasons.append(node('dt',labels[catalog.findIndex(c=>c.rule_id===item.rule_id)]||item.rule_id),node('dd',sentence(item.reason)));
  $('#duration').textContent='Checked in '+duration_ms+'ms · '+checks_run+' checks run';
  result.hidden=false;
  notice.textContent='';
  (useSample ? replay : heading).focus({preventScroll:true});
  result.scrollIntoView({block:'start',behavior:reduced.matches?'instant':'smooth'});
}
function lock(busy){
  for(const ctrl of [...tabs,reset,run])ctrl.disabled=busy;
  input.readOnly=busy;
  $('#scenario').setAttribute('aria-busy',busy);
}
async function init(){
  lock(true);
  notice.textContent='Loading campaigns…';
  try{
    const data=await demoAPI();
    scenarios=data.scenarios;
    if(!useSample) setCatalog(data);
    if(!tabs.every(tab=>scenarios.some(s=>s.channel===tab.id))) throw new Error('A campaign channel is missing.');
    tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-controls','scenario');
      tab.onclick=()=>choose(tab);
      tab.onkeydown=e=>{
        const pos={ArrowLeft:(i+tabs.length-1)%tabs.length,ArrowRight:(i+1)%tabs.length,Home:0,End:tabs.length-1}[e.key];
        if(pos==null)return;
        e.preventDefault();
        choose(tabs[pos]);tabs[pos].focus();
      };
    });
    choose(tabs[0]);
    lock(false);
  }catch(err){
    notice.textContent='Couldn’t load the sample campaigns. '+err.message;
    const retry=node('button','Retry');
    retry.onclick=init;
    notice.append(retry);
    const preview=node('button','Use saved examples');
    preview.onclick=()=>{
      useSample=true;
      $('.sample').hidden=false;
      setCatalog(sample['GET /api/demo/scenarios']);
      init();
    };
    notice.append(preview);
  }
}
input.oninput=clearResult;
reset.onclick=()=>{resetDraft();input.focus();};
run.onclick=async()=>{
  clearResult();
  lock(true);
  $('span',run).textContent='Checking…';
  try{
    render(await demoAPI({channel:current.channel,subject:current.draft.subject,body:input.value}));
  }catch(err){
    notice.textContent='Couldn’t run the checks. '+err.message;
  }finally{
    lock(false);
    $('span',run).textContent='Run the checks';
  }
};
function messageLine(text){
  const p=node('p');
  for(const part of text.split(/(\.\s+)/)){
    if(!part)continue;
    p.append(node('span',part.slice(0,1),'initial'),document.createTextNode(part.slice(1)));
  }
  return p;
}

// Match by ID so even an unordered response renders in the scenarios grid order.
const stylesByStatus={
  passed:['pass','Passed'],
  failed:['fail','Failed'],
  could_not_verify:['skip-cell','Couldn’t verify'],
  not_applicable:['absent','Not applicable']
};
function mapResult(answer){
  const waffle=$('.flags'), legend=$('.legend'), caption=$('.flag-detail');
  waffle.replaceChildren();
  legend.replaceChildren();
  caption.replaceChildren();
  const checks=answer.checks;
  const states=new Map((Array.isArray(checks)?checks:[]).map(c=>[c?.rule_id,c?.status]));
  if(!Array.isArray(checks) || checks.length!==catalog.length ||
     !catalog.every(c=>Object.hasOwn(stylesByStatus,states.get(c.rule_id)))){
    waffle.hidden=true;
    caption.textContent='The response didn’t include a valid status for every check. The grid is unavailable.';
    return;
  }
  waffle.hidden=false;
  const totals={passed:0,failed:0,could_not_verify:0,not_applicable:0};
  const cells=catalog.map(({rule_id,plain,group},i)=>{
    const status=states.get(rule_id);
    const [style,description]=stylesByStatus[status];
    totals[status]++;
    const cell=node('button',null,'square '+style);
    cell.type='button';
    cell.dataset.ruleId=rule_id;
    cell.dataset.group=group;
    cell.dataset.status=status;
    cell.style.setProperty('--cell',i);
    cell.title=displayPlain(plain);
    cell.setAttribute('aria-label',numberFor(i)+' · '+description+'. '+displayPlain(plain));
    cell.onkeydown=e=>moveOnBoard(e,cells,i);
    cell.onfocus=cell.onclick=()=>select(i);
    cell.onpointerenter=e=>{if(e.pointerType==='mouse') describe(i)};
    cell.onpointerleave=()=>describe(selected);
    return cell;
  });
  let selected;
  function describe(i){
    const {rule_id,plain}=catalog[i];
    const status=stylesByStatus[states.get(rule_id)][1];
    caption.replaceChildren(node('b',numberFor(i)+' · '+labels[i]+' · '+status),node('span',displayPlain(plain)));
  }
  function select(i){
    selected=i;
    cells.forEach((cell,n)=>{
      cell.tabIndex=n===i?0:-1;
      cell.setAttribute('aria-pressed',n===i);
    });
    describe(i);
  }
  waffle.append(...cells);
  const firstFailure=cells.findIndex(cell=>cell.dataset.status==='failed');
  select(firstFailure<0?0:firstFailure);
  for(const [key,[style,label]] of Object.entries(stylesByStatus)){
    const row=node('li');
    const swatch=node('i',null,style);
    swatch.setAttribute('aria-hidden','true');
    row.append(swatch,node('span',label),node('b',String(totals[key])));
    legend.append(row);
  }
}
init();
