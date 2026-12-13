/* Percorso: assets/notch/js/core.js
 * Namespace AykoNotch: configurazione, bus eventi, stato condiviso, utilità. Nessun accesso al DOM del notch. */
(function(){'use strict';
const N=window.AykoNotch=window.AykoNotch||{};
N.version='2.0';N.modules={};N.providers={};N.ui={};

/* ---- configurazione (override: window.AYKO_NOTCH_CONFIG o query string ?mock=0&dev=0&fx=lite) ---- */
const q=new URLSearchParams(location.search);
const cfg=Object.assign({
  mock:true,          // true finché non esistono provider reali (media, agenti, sistema): usa i dati simulati
  dev:true,           // mostra la scheda Demo con i controlli per provare ogni stato
  mockAutoplay:false, // il player simulato parte da solo
  fx:'full'           // 'full' | 'lite' (senza macchie ambientali animate)
},window.AYKO_NOTCH_CONFIG||{});
['mock','dev','mockAutoplay'].forEach(k=>{if(q.has(k)) cfg[k]=q.get(k)!=='0';});
if(q.has('fx')) cfg.fx=q.get('fx');
N.config=cfg;
N.reducedMotion=typeof matchMedia==='function'&&matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ---- bus eventi ---- */
const L={};
N.bus={
  on(e,f){(L[e]=L[e]||[]).push(f);return()=>N.bus.off(e,f);},
  off(e,f){L[e]=(L[e]||[]).filter(x=>x!==f);},
  emit(e,p){(L[e]||[]).slice().forEach(f=>{try{f(p);}catch(err){console.error('[notch bus]',e,err);}});}
};

/* ---- stato condiviso: una fetta per dominio, aggiornata dai provider (mock o reali) ---- */
N.state={
  sys:{listening:false,speaking:false,focus:false,llm:'unknown',confirm:''},
  media:null,                       // {track,index,playing,position,duration}
  agents:[],                        // [{id,name,status,task,progress,approval}]
  shelf:{items:[],dragging:false},
  system:null,                      // {cpu,ram,gpu,temp,net,disk} con storico
  hud:null,                         // {kind,value}
  inbox:[],                         // notifiche del canale
  banner:null                       // banner corrente
};
N.setState=function(slice,patch){
  const cur=N.state[slice],plain=v=>v&&typeof v==='object'&&!Array.isArray(v);
  N.state[slice]=(plain(patch)&&plain(cur))?Object.assign({},cur,patch):patch;
  N.bus.emit('state:'+slice,N.state[slice]);
};

/* ---- utilità ---- */
N.$=id=>document.getElementById(id);
N.el=(tag,props={},...kids)=>{
  const e=document.createElement(tag);
  for(const[k,v]of Object.entries(props)){
    if(v==null||v===false) continue;
    if(k==='class') e.className=v; else if(k==='text') e.textContent=v;
    else if(k.startsWith('on')) e.addEventListener(k.slice(2),v);
    else e.setAttribute(k,v===true?'':v);
  }
  kids.flat().forEach(c=>c!=null&&e.append(c));
  return e;
};
N.clean=s=>String(s).replace(/\s+/g,' ').trim();
N.parse=p=>{try{return JSON.parse(p)||{};}catch(e){return {};}};
N.clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
N.fmtTime=s=>{s=Math.max(0,Math.round(s));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');};
N.fmtSize=b=>b<1024?b+' B':b<1048576?(b/1024).toFixed(1)+' KB':(b/1048576).toFixed(1)+' MB';
N.storage={get:k=>{try{return localStorage.getItem(k);}catch(e){return null;}},set:(k,v)=>{try{localStorage.setItem(k,v);}catch(e){}}};
/* normalizza le metriche del backend ({cpu:{value,history}}) e quelle legacy dei mock ({cpu:{v,h}}) */
N.normSystem=function(s){
  if(!s) return null;
  const n=o=>({v:o&&o.value!=null?+o.value:+((o&&o.v)||0),h:(o&&(o.history||o.h))||[]});
  return {cpu:n(s.cpu),ram:n(s.ram),gpu:n(s.gpu),temp:n(s.temp),
    net:{down:+(s.net&&s.net.down||0),up:+(s.net&&s.net.up||0),h:(s.net&&(s.net.history||s.net.h))||[]},
    disk:{v:+(s.disk&&(s.disk.value!=null?s.disk.value:s.disk.v)||0),read:+(s.disk&&s.disk.read||0),write:+(s.disk&&s.disk.write||0),
      free:+(s.disk&&s.disk.free||0),total:+(s.disk&&s.disk.total||0),h:(s.disk&&(s.disk.history||s.disk.h))||[]}};
};
/* chiamata sicura al bridge Python (no-op se assente) */
N.call=(name,...a)=>{const b=N.bridge;if(b&&typeof b[name]==='function'){try{return b[name](...a);}catch(e){console.warn('[notch bridge]',name,e);}}};

/* conferma a due click per azioni distruttive */
N.disarm=function(b){
  if(!b.dataset.armed) return;
  clearTimeout(b._t);b.replaceChildren(...b._orig);b.classList.remove('danger');delete b.dataset.armed;
};
N.guarded=function(b,needConfirm,run){
  if(!needConfirm){run();return;}
  if(b.dataset.armed){N.disarm(b);run();return;}
  b._orig=Array.from(b.childNodes);b.dataset.armed='1';b.replaceChildren('Conferma?');b.classList.add('danger');
  b._t=setTimeout(()=>N.disarm(b),4000);
};
})();
