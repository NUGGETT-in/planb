'use strict';
const $ = (q, root=document) => root.querySelector(q);
const all = (q, root=document) => [...root.querySelectorAll(q)];
const sample = JSON.parse($('#sample').textContent);
// File previews use the supplied sample. Hosting enables the same-origin API.
const useSample = location.protocol === 'file:';
const repositoryURL = ''; // Set the public GitHub URL once available.
if(repositoryURL){
  for(const link of all('a.repo')){
    link.href=repositoryURL;
    link.target='_blank';
    link.rel='noopener noreferrer';
    link.removeAttribute('aria-disabled');
    link.removeAttribute('title');
  }
}
if(useSample){
  $('#play-intro').textContent=$('#play-intro').textContent.replace(' and the real checks waffled runs','');
}
async function demoAPI(payload) {
  const path = payload ? '/api/demo/check' : '/api/demo/scenarios';
  if (useSample) {
    if (!payload) return sample['GET ' + path];
    await new Promise(resolve => setTimeout(resolve, 400));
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
    throw new Error('Request failed (' + response.status + '). ' + reason.slice(0,250));
  }
  return response.json();
}
$('.sample').hidden = !useSample;

// The hero stops at the finding and waits for a manual fix.
const demo = $('.demo');
const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const fix = $('#fix'), replay = $('button.replay');
let timers = [];
function step(state){
  demo.dataset.step=state;
  const corrected=['recheck','clean'].includes(state);
  for(const el of all('.value, .draft-number',demo)) el.textContent=corrected?'20%':'50%';
  updateHeroLabels(state);
  fix.hidden=state!=='finding';
  if(state==='finding') $('#demo-live').textContent='2 things to fix before sending. The brief says 20%. The campaign says 50%.';
  if(state==='clean') $('#demo-live').textContent='Good to go. The draft now says 20%.';
}
function stopTimers(){
  timers.forEach(clearTimeout);
  timers=[];
}
function catchOffer(){
  stopTimers();
  if(reduced.matches) return step('finding');
  step('start');
  timers=[[1500,'checking'],[2500,'blocked'],[3500,'finding']].map(([ms,state])=>setTimeout(()=>step(state),ms));
}
replay.onclick=()=>{
  stopTimers();
  step('finding');
};
fix.onclick=()=>{
  stopTimers();
  replay.focus({preventScroll:true});
  if(reduced.matches) return step('clean');
  step('recheck');
  timers.push(setTimeout(()=>step('clean'),440));
};
reduced.addEventListener('change',()=>{
  if(!reduced.matches)return;
  stopTimers();
  step(['clean','recheck'].includes(demo.dataset.step)?'clean':'finding');
});

// Each slot is a scheduled campaign. Fill the calendar once, on entry.
const calendar=$('.calendar');
if(!reduced.matches && 'IntersectionObserver' in window){
  calendar.classList.add('waiting');
  const arrival=new IntersectionObserver(entries=>{
    if(entries.some(entry=>entry.isIntersecting)){
      calendar.classList.remove('waiting');
      arrival.disconnect();
    }
  },{threshold:0.22});
  arrival.observe(calendar);
}
const markers=all('[data-pin]'), notes=all('.notes button');
function selectNote(index,announce){
  markers.forEach(btn=>{
    btn.setAttribute('aria-pressed',Number(btn.dataset.pin)===index);
    btn.setAttribute('aria-controls','note-'+btn.dataset.pin);
  });
  notes.forEach((btn,i)=>{
    btn.setAttribute('aria-expanded',i===index);
    $('#note-'+i).hidden=i!==index;
  });
  if(announce) $('#note-live').textContent=notes[index].lastChild.textContent+'. '+$('#note-'+index).textContent;
}
markers.forEach(btn=>btn.onclick=()=>selectNote(Number(btn.dataset.pin),true));
notes.forEach((btn,i)=>btn.onclick=()=>selectNote(btn.getAttribute('aria-expanded')==='true'?-1:i,false));
selectNote(0,false);

// Draft state and verdict rendering
const tabs = all('[role=tab]'), input=$('#body'), run=$('#run'), reset=$('#reset'), result=$('#result'), notice=$('#notice');
let scenarios, current;
function clearResult(){
  notice.textContent='';
  result.hidden=true;
  $('.count').textContent=input.value.length + ' / 1,000';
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
      ref.href='#checks';
      ref.onclick=()=>pick(Number(rect.dataset.n));
      meta.prepend(ref);
    }
    card.append(meta,messageLine(f.message));
    const values=node('div',null,'evidence');
    for(const [key,value] of [['The brief',e.brief_says],['The draft',e.campaign_says]]){
      if(value==null) continue;
      const box=node('div');
      box.append(node('span',key),node('strong',value));
      values.append(box);
    }
    if(values.children.length)card.append(values);
    if(f.fix_in){
      const path=f.fix_in.split('›').map(part=>sentence(part.trim())).join(' › ');
      card.append(node('code','Fix it in: '+path));
    }
    list.append(card);
  }
  const details=$('details',result);
  details.hidden=!skipped.length;
  details.open=verdict==='incomplete';
  $('summary .skipped-label',details).textContent=skipped.length+(skipped.length===1?' check needs a live connection, so the demo skips it. In MoEngage it runs.':' checks need a live connection, so the demo skips them. In MoEngage they run.');
  const reasons=$('dl',details);
  reasons.replaceChildren();
  for(const item of skipped)reasons.append(node('dt',item.rule_id),node('dd',sentence(item.reason)));
  $('#duration').textContent='Checked in '+duration_ms+'ms · '+checks_run+' checks run';
  result.hidden=false;
  notice.textContent='';
  heading.focus({preventScroll:true});
  result.scrollIntoView({block:'start',behavior:reduced.matches?'instant':'smooth'});
}
function lock(busy){
  for(const ctrl of [...tabs,reset,run])ctrl.disabled=busy;
  input.readOnly=busy;
  $('#scenario').setAttribute('aria-busy',busy);
}
async function init(){
  lock(true);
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
// Shared navigation between the hero and the rule explorer
const tiles=all('.big .square'), links=all('.live .square'), categories=all('.group');
// The API owns grid order and descriptions. Display names and artwork follow rule IDs.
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
const labels=[];
let catalog, active;
const tileById=id=>tiles.find(t=>t.dataset.id===id);
const numberFor=i=>String(i+1).padStart(2,'0');
function displayPlain(text){
  return sentence(text.replace(/\bwhatsapp\b/gi,'WhatsApp').replace(/\bsms\b/gi,'SMS'));
}
function setCatalog({checks,groups}){
  if(!Array.isArray(checks) || checks.length!==tiles.length ||
     new Set(checks.map(c=>c.rule_id)).size!==tiles.length ||
     !checks.every(c=>typeof c.plain==='string' && c.plain.trim() && Object.hasOwn(presentation,c.rule_id))){
    throw new Error('The list of 28 campaign checks is missing or has changed.');
  }
  const byGroup=new Map(categories.map(button=>[button.dataset.group,button]));
  if(!Array.isArray(groups) || groups.length!==byGroup.size ||
     new Set(groups.map(g=>g.group)).size!==byGroup.size ||
     !checks.every(c=>byGroup.has(c.group)) ||
     !groups.every(g=>byGroup.has(g.group) && typeof g.question==='string' &&
       g.count===checks.filter(c=>c.group===g.group).length)){
    throw new Error('The campaign checks do not match the supplied question groups.');
  }
  const selected=tiles[active]?.dataset.id || 'brief_offer_matches';
  catalog=checks;
  checks.forEach(({rule_id,plain,group},i)=>{
    const [icon,label]=presentation[rule_id];
    const tile=tiles[i],link=links[i];
    labels[i]=label;
    for(const item of [tile,link]){
      item.dataset.id=rule_id;
      item.dataset.group=group;
      item.setAttribute('aria-label',numberFor(i)+' · '+label+'. '+displayPlain(plain));
    }
    link.classList.toggle('offer-issue',rule_id==='brief_offer_matches'||rule_id==='brief_copy_matches');
    tile.dataset.note=displayPlain(plain);
    $('use',tile).setAttribute('href','#g'+icon);
    $('span',tile).textContent=label;
    $('.caught i:nth-child('+(i+1)+')').classList.toggle('offer-issue',link.classList.contains('offer-issue'));
  });
  for(const {group,question,count} of groups){
    const button=byGroup.get(group);
    $('b',button).textContent=sentence(question);
    $('code',button).textContent=String(count).padStart(2,'0');
    $('.groups').append(button);
    all('i',button).forEach((dot,i)=>dot.classList.toggle('lit',tiles[i].dataset.group===button.dataset.group));
  }
  defaultCaption();
  pick(checks.findIndex(c=>c.rule_id===selected));
  updateHeroLabels(demo.dataset.step);
}
function updateHeroLabels(state){
  for(const cell of all('.live .offer-issue')){
    const i=Number(cell.dataset.n);
    const suffix=state==='clean'?' Passed.':['blocked','finding'].includes(state)?' Finding.':'';
    cell.setAttribute('aria-label',numberFor(i)+' · '+labels[i]+'. '+displayPlain(catalog[i].plain)+suffix);
  }
}
function pick(n,focus=false){
  active=(n+28)%28;
  const tile=tiles[active], group=tile.dataset.group;
  tiles.forEach((t,i)=>{
    t.tabIndex=i===active?0:-1;
    t.setAttribute('aria-pressed',i===active);
    t.classList.toggle('related',t.dataset.group===group);
  });
  categories.forEach(t=>t.setAttribute('aria-pressed',t.dataset.group===group));
  $('#number').textContent=String(active+1).padStart(2,'0');
  $('#rule-name').textContent=labels[active];
  $('#rule-note').textContent=tile.dataset.note;
  if(focus) tile.focus();
}
function moveOnBoard(e,items,n){
  const pos={ArrowLeft:n-1,ArrowRight:n+1,ArrowDown:n+7,ArrowUp:n-7,Home:0,End:27}[e.key];
  if(pos===undefined)return;
  e.preventDefault();
  const id=(pos+28)%28;
  if(items===tiles)pick(id,true);
  else {
    items.forEach((el,i)=>el.tabIndex=i===id?0:-1);
    items[id].focus();
  }
}
categories.forEach(t=>t.onclick=()=>pick(tiles.findIndex(x=>x.dataset.group===t.dataset.group)));
tiles.forEach((t,n)=>{
  t.onclick=()=>pick(n);
  t.onkeydown=e=>moveOnBoard(e,tiles,n);
});
$('#prev').onclick=()=>pick(active-1);
$('#next').onclick=()=>pick(active+1);
const showName=n=>{
  $('#readout>span:last-child').textContent=String(n+1).padStart(2,'0')+' · '+labels[n];
  all('#readout i').forEach((el,i)=>el.classList.toggle('lit',i===n));
};
links.forEach((a,n)=>{
  a.onkeydown=e=>moveOnBoard(e,links,n);
  a.onpointerenter=a.onfocus=()=>showName(n);
  a.onclick=()=>pick(n);
});
function defaultCaption(){
  $('#readout>span:last-child').textContent='Explore a square to see its check';
  all('#readout i').forEach((el,i)=>el.classList.toggle('lit',tiles[i].dataset.group===catalog[0].group));
}
$('.live').onpointerleave=defaultCaption;
$('.live').onfocusout=defaultCaption;
// The rest of the page remains usable while the hosted playground connects.
setCatalog(sample['GET /api/demo/scenarios']);
catchOffer();
// Preserve the API text. Only sentence initials get a visual capitalization treatment.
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
