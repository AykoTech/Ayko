/* Percorso: assets/notch/js/modules/inbox.js
 * Inbox del canale: elenco persistente, badge, banner (card a pillola chiusa, striscia a pannello aperto).
 * Le notifiche arrivano dal backend; in demo si possono creare con N.inbox.demo(). */
(function(N){'use strict';
const I=N.inbox={};
const {el,icon}=N;
let list,count,tools,strip,stripTitle,stripBody,stripActs,empty;
let banner=null;

const LEVEL={passive:'',active:'', 'time-sensitive':'urgente'};
function when(ts){
  try{return new Date((ts||0)*1000).toLocaleTimeString('it-IT',{hour:'2-digit',minute:'2-digit'});}catch(e){return'';}
}
function norm(p){
  if(!p) return null;
  const n=p.notification||p;
  return {id:n.id,title:n.title||'Notifica',subtitle:n.subtitle||'',body:n.body||'',level:n.level||'active',
    source:n.source||'',open:n.open||null,actions:p.actions||n.actions||[],agentKey:p.agentKey||null,
    sticky:!!p.sticky,remaining:p.remaining||n.duration||0,delivered_at:n.delivered_at||Date.now()/1000};
}
function act(id,action){N.call('inboxAction',id,action);}

/* ------------------------------------------------------------------ elenco */

function actionsFor(item){
  const out=[];
  (item.actions||[]).forEach((a,i)=>{
    const b=el('button',{type:'button',class:'btn',text:a.title||'Azione'});
    b.addEventListener('click',e=>{e.stopPropagation();act(item.id,'action:'+i);});out.push(b);
  });
  if(item.open&&item.open.url){const b=el('button',{type:'button',class:'btn primary',text:'Apri'});b.addEventListener('click',e=>{e.stopPropagation();act(item.id,'open');});out.push(b);}
  if(item.agentKey){const b=el('button',{type:'button',class:'btn primary',text:'Apri terminale'});b.addEventListener('click',e=>{e.stopPropagation();N.call('agentAction',item.agentKey,'focus');});out.push(b);}
  const rm=el('button',{type:'button',class:'ib rm','aria-label':'Rimuovi',title:'Rimuovi'},icon('x'));
  rm.addEventListener('click',e=>{e.stopPropagation();act(item.id,'remove');});
  return out.concat([rm]);
}

function row(item){
  const unread=!item.read;
  const r=el('div',{class:'note'+(unread?' unread':''),'data-level':item.level,'data-id':item.id,tabindex:'0'},
    el('span',{class:'ndot'}),
    el('div',{class:'nmain'},
      el('div',{class:'nhead'},el('b',{text:item.title}),el('span',{class:'nsrc',text:item.source||''}),el('time',{text:when(item.delivered_at)})),
      item.subtitle?el('small',{class:'nsub',text:item.subtitle}):null,
      item.body?el('p',{class:'nbody',text:item.body}):null,
      el('div',{class:'nacts'},actionsFor(item))));
  r.addEventListener('click',()=>{if(unread) act(item.id,'read');});
  r.addEventListener('keydown',e=>{if(e.key==='Enter') act(item.id,'open');});
  return r;
}

I.render=function(){
  const items=N.state.inbox||[];
  if(!list) return;
  list.replaceChildren(...(items.length?items.map(row):[empty]));
  const unread=items.filter(i=>!i.read).length;
  if(count) count.textContent=items.length?(items.length+' · '+unread+' non lette'):'Nessuna notifica';
  N.panel.setBadge('inbox',unread||'');
  N.panel.setPip('inbox',items.some(i=>i.level==='time-sensitive'&&!i.read));
  if(tools) tools.hidden=!items.length;
};

I.apply=function(items){
  N.setState('inbox',Array.isArray(items)?items:[]);
  I.render();
};

/* ------------------------------------------------------------------ banner */

function bannerActions(b){
  const out=[];
  (b.actions||[]).forEach((a,i)=>{
    const btn=el('button',{type:'button',class:'btn'+(i===0?' primary':''),text:a.title||'Azione'});
    btn.addEventListener('click',()=>act(b.id,'action:'+i));out.push(btn);
  });
  if(b.open&&b.open.url){const btn=el('button',{type:'button',class:'btn',text:'Apri'});btn.addEventListener('click',()=>act(b.id,'open'));out.push(btn);}
  if(b.agentKey){const btn=el('button',{type:'button',class:'btn primary',text:'Apri terminale'});btn.addEventListener('click',()=>N.call('agentAction',b.agentKey,'focus'));out.push(btn);}
  const close=el('button',{type:'button',class:'btn',text:'Chiudi'});
  close.addEventListener('click',()=>N.call('bannerAction','dismiss'));
  out.push(close);
  return out;
}

function showStrip(b){
  if(!strip) return;
  strip.hidden=!b;
  if(!b) return;
  strip.dataset.level=b.level||'active';
  stripTitle.textContent=b.title;
  stripBody.textContent=[b.subtitle,b.body].filter(Boolean).join(' · ');
  stripActs.replaceChildren(...bannerActions(b));
  N.ui.fit();
}

I.banner=function(payload){
  banner=norm(payload);
  N.setState('banner',banner);
  const panel=N.ui.level()==='panel';
  showStrip(panel?banner:null);
  if(!banner){
    if(N.cards.card&&N.cards.card.kind==='channel') N.cards.hide();
    return;
  }
  if(panel) return;
  const ttl=banner.sticky?0:Math.max(4000,(banner.remaining||8)*1000);
  N.cards.show({kind:'channel',tone:banner.level==='time-sensitive'?'urgent':(banner.level==='passive'?'info':'warn'),
    title:banner.title,body:[banner.subtitle,banner.body].filter(Boolean).join('\n'),ttl,
    actions:bannerActions(banner)});
};

/* ------------------------------------------------------------------ demo */

I.demo=function(){
  const samples=[
    {id:'demo-1',title:'Build completata',body:'ayko-dashboard · 2m 14s',level:'active',source:'CI',duration:8,banner:'temporary'},
    {id:'demo-2',title:'Batteria quasi scarica',body:'12% rimasto: collega il caricabatterie.',level:'time-sensitive',source:'Sistema',duration:12,banner:'temporary'},
    {id:'demo-3',title:'Aggiornamento disponibile',body:'Nuova versione del modello locale.',level:'passive',source:'Ayko',duration:6,banner:'temporary'}
  ];
  const n=samples[Math.floor(Math.random()*samples.length)];
  I.apply([Object.assign({},n,{delivered_at:Date.now()/1000,read:false})].concat(N.state.inbox||[]));
  I.banner({notification:n,actions:[],sticky:false,remaining:n.duration});
};

N.modules.inbox={init(){
  const page=document.querySelector('.page[data-page="inbox"]');
  strip=N.$('bannerStrip');stripTitle=N.$('bannerTitle');stripBody=N.$('bannerBody');stripActs=N.$('bannerActions');
  list=el('div',{class:'notes'});
  count=el('small');
  tools=el('div',{class:'ntools'},
    el('button',{type:'button',class:'btn',text:'Segna lette',onclick:()=>N.call('inboxAction','','readAll')}),
    (()=>{const b=el('button',{type:'button',class:'btn',text:'Svuota'});b.addEventListener('click',()=>N.guarded(b,true,()=>N.call('inboxAction','','clear')));return b;})());
  empty=el('div',{class:'nempty'},icon('inbox'),el('b',{text:'Nessuna notifica'}),el('span',{text:'Il canale locale scrive qui gli avvisi degli script e degli agenti.'}));
  page.append(el('div',{class:'nbar'},el('b',{text:'Inbox'}),count,el('span',{class:'sp'})),list,tools);
  N.bus.on('state:inbox',I.render);
  I.render();
}};
})(window.AykoNotch);
