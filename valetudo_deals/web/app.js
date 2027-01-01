'use strict';
const $=id=>document.getElementById(id);
let data=null, draft=new Map(), saving=false, loading=false, wordDirty=false;
const fmtTime=x=>x ? new Date(x*1000).toLocaleString(undefined,{dateStyle:'short',timeStyle:'short'}) : '—';
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
function notice(text,error=false){$('notice').textContent=text;$('notice').className=error?'error':'';}
async function request(path,body){
  const init={cache:'no-store',credentials:'same-origin'};
  if(body!==undefined){init.method='POST';init.headers={'Content-Type':'application/json','X-Deal-CSRF':data.csrf};init.body=JSON.stringify(body);}
  const res=await fetch('./api/'+path,init), result=await res.json();
  if(!res.ok)throw Error(result.error||('HTTP '+res.status));
  return result;
}
function status(){
  if(!data)return;
  const s=data.status;
  $('scanner').textContent=s.scanning?'Scanning…':s.pending?'Scan queued':s.last_error?'Attention needed':'Ready';
  $('next').textContent=s.last_error||('Next scan: '+fmtTime(s.next_scan));
  $('mode').textContent=data.dry_run?'Dry run':'Live';
  $('last').textContent='Last scan: '+fmtTime(s.last_scan)+(s.last_scan?' · '+s.last_count+' offers':'');
  $('enabled').textContent=data.models.filter(m=>m.enabled).length+' / '+data.models.length;
  $('vision').textContent=data.image_recognition?s.vision:'Image recognition off';
  $('scan').disabled=s.scanning||s.pending;
  $('version').textContent='v'+data.version;
}
function priceButtons(){
  $('save').disabled=!draft.size||saving;
  $('save').textContent=draft.size?'Save '+draft.size+' change'+(draft.size===1?'':'s'):'Save changes';
  $('reset').disabled=saving||!data||!data.models.some(m=>m.custom);
  $('filter-save').disabled=saving||!wordDirty||!data;
}
function edit(m,key,value,row){
  const original=data.models.find(x=>x.name===m.name),next={...(draft.get(m.name)||original),[key]:value};
  if(['max_price','enabled','exceptional_only'].every(k=>next[k]===original[k]))draft.delete(m.name);
  else draft.set(m.name,next);
  row.classList.toggle('edited',draft.has(m.name));
  row.classList.toggle('disabled-row',!next.enabled);
  priceButtons();
}
function renderModels(){
  if(!data)return;
  const q=$('search').value.toLowerCase(), f=$('model-filter').value, body=$('models');body.replaceChildren();
  for(const original of data.models){
    const m=draft.get(original.name)||original;
    if(!m.name.toLowerCase().includes(q)||f==='enabled'&&!m.enabled||f==='disabled'&&m.enabled||f==='exceptional'&&!m.exceptional_only)continue;
    const row=node('tr');row.classList.toggle('edited',draft.has(m.name));row.classList.toggle('disabled-row',!m.enabled);
    const name=node('td');name.append(node('span',m.name,'model-name'));
    if(m.note)name.append(node('small',m.note,'model-note'));row.append(name);
    const amount=node('input');amount.type='number';amount.min='0';amount.max='10000';amount.step='1';amount.value=m.max_price;amount.setAttribute('aria-label',m.name+' maximum price');
    amount.addEventListener('input',()=>{edit(m,'max_price',amount.value===''?null:Number(amount.value),row);});
    const priceCell=node('td');priceCell.append(amount);row.append(priceCell);
    for(const [key,label] of [['enabled','enabled'],['exceptional_only','exceptional only']]){
      const cell=node('td'),box=node('input');box.type='checkbox';box.checked=m[key];box.setAttribute('aria-label',m.name+' '+label);
      box.addEventListener('change',()=>edit(m,key,box.checked,row));cell.append(box);row.append(cell);
    }
    body.append(row);
  }
  if(!body.children.length){const r=node('tr'),c=node('td','No matching models.');c.colSpan=4;r.append(c);body.append(r);}
  priceButtons();
}
function renderDeals(){
  if(!data)return;const root=$('deals'),filter=$('deal-filter').value;root.replaceChildren();
  const rows=data.history.filter(d=>filter==='all'||filter===d.delivery);
  if(!rows.length){root.append(node('div','No recorded deals yet. New matches will appear after a scan.','empty'));return;}
  for(const d of rows){
    const card=node('article',undefined,'deal'),head=node('div',undefined,'deal-head');
    head.append(node('h3',d.model||'Unknown model'),node('span',d.price||'Price unknown','deal-price'));card.append(head);
    card.append(node('p',d.title||'','deal-title'));
    const meta=node('div',undefined,'deal-meta');meta.append(node('span',d.delivery==='live'?'Submitted to HA':d.delivery==='preview'?'Dry run':d.delivery==='review'?'Needs review':'Delivery pending','pill'),node('span',d.location||'Slovakia'),node('span',fmtTime(d.at)));card.append(meta);
    if(d.limit!==null)card.append(node('small','Alert ceiling: €'+d.limit));
    if(d.note)card.append(node('p',d.note,'deal-note'));
    try{const u=new URL(d.url);if(u.protocol==='https:'&&u.hostname==='elektro.bazos.sk'){const a=node('a','Open listing ↗');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';card.append(a);}}catch{}
    root.append(card);
  }
}
async function refresh(){
  if(loading||saving)return;loading=true;
  try{
    const next=await request('state');
    if(saving)return;
    if((draft.size||wordDirty)&&data&&(next.revision!==data.revision||next.csrf!==data.csrf)){
      notice('Settings changed in another session. Reload the page before saving.',true);
      data.status=next.status;data.history=next.history;status();renderDeals();return;
    }
    const changed=!data||next.revision!==data.revision||next.csrf!==data.csrf;data=next;status();renderDeals();if(changed&&!draft.size)renderModels();if(changed&&!wordDirty)renderWords();
  }catch(e){notice('Cannot connect to dashboard: '+e.message,true);}
  finally{loading=false;}
}
async function save(){
  if(!data||!draft.size||saving)return;
  const models=[...draft.values()].map(({name,max_price,enabled,exceptional_only})=>({name,max_price,enabled,exceptional_only}));
  if(models.some(m=>!Number.isInteger(m.max_price)||m.max_price<0||m.max_price>10000)){notice('Enter a whole euro amount between 0 and 10000 for each model.',true);return;}
  saving=true;priceButtons();
  try{data=await request('prices',{revision:data.revision,models});draft.clear();status();renderModels();notice('Prices saved. They will apply to the next scan.');}
  catch(e){notice(e.message,true);}
  finally{saving=false;priceButtons();}
}
async function reset(){
  if(!data||saving||!confirm('Restore the original YAML price settings and discard all dashboard price changes?'))return;
  saving=true;priceButtons();
  try{data=await request('prices/reset',{revision:data.revision});draft.clear();status();renderModels();notice('Restored YAML price settings.');}
  catch(e){notice(e.message,true);}
  finally{saving=false;priceButtons();}
}
function currentWords(){return $('blocked-words').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);}
function wordCount(){$('word-count').textContent=currentWords().length+' / 100 phrases';}
function renderWords(){
  if(!data)return;
  $('builtin-words').replaceChildren(...data.builtin_blocked_words.map(w=>node('span',w,'pill')));
  $('supported-brands').replaceChildren(...data.supported_brands.map(w=>node('span',w,'pill')));
  $('blocked-words').disabled=false;
  $('blocked-words').value=data.blocked_words.join('\n');
  wordCount();priceButtons();
}
async function saveWords(){
  if(!data||!wordDirty||saving)return;
  const words=currentWords();
  if(words.length>100||words.some(w=>w.length>80)){notice('Use up to 100 words or phrases, at most 80 characters each.',true);return;}
  saving=true;priceButtons();
  try{data=await request('words',{revision:data.revision,words});wordDirty=false;renderWords();status();notice('Word filter saved. New and queued alerts will be checked against it.');}
  catch(e){notice(e.message,true);}
  finally{saving=false;priceButtons();}
}
function tab(selected){
  for(const name of ['deals','prices','filters']){
    $(name+'-panel').hidden=name!==selected;
    $(name+'-tab').setAttribute('aria-selected',String(name===selected));
  }
}
$('prices-tab').addEventListener('click',()=>tab('prices'));$('deals-tab').addEventListener('click',()=>tab('deals'));$('filters-tab').addEventListener('click',()=>tab('filters'));
$('blocked-words').addEventListener('input',()=>{wordDirty=JSON.stringify(currentWords())!==JSON.stringify(data?.blocked_words||[]);wordCount();priceButtons();});
$('filter-save').addEventListener('click',saveWords);
$('search').addEventListener('input',renderModels);$('model-filter').addEventListener('change',renderModels);$('deal-filter').addEventListener('change',renderDeals);
$('save').addEventListener('click',save);$('reset').addEventListener('click',reset);
$('scan').addEventListener('click',async()=>{if(!data)return;$('scan').disabled=true;try{await request('scan',{});notice('Scan requested.');await refresh();}catch(e){notice(e.message,true);$('scan').disabled=false;}});
window.addEventListener('beforeunload',event=>{if(draft.size||wordDirty){event.preventDefault();event.returnValue='';}});
refresh();setInterval(refresh,5000);
