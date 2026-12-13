/* Percorso: assets/notch/js/pill.js
 * Cosa mostra la pillola a riposo. Una sola sorgente alla volta, per priorità:
 * HUD > toast > elaborazione > voce > agente AI attivo > media in riproduzione > riposo. */
(function(N){'use strict';
const P=N.pill={toast:null,busy:false};
let mini,txt,L,R,sig='',tToast=0;
const {el,icon}=N;

const AGENT_COLOR={thinking:'167,139,250',running:'52,224,161',waiting:'255,176,32',done:'52,224,161',error:'255,92,122'};
const AGENT_LABEL={thinking:'ragiona',running:'in esecuzione',waiting:'attende approvazione',done:'completato',error:'errore'};

function hslToRgb(h,s,l){
  s/=100;l/=100;const k=n=>(n+h/30)%12,a=s*Math.min(l,1-l),f=n=>l-a*Math.max(-1,Math.min(k(n)-3,Math.min(9-k(n),1)));
  return[Math.round(255*f(0)),Math.round(255*f(8)),Math.round(255*f(4))];
}
N.hslToRgb=hslToRgb;

function topAgent(){
  const rank={waiting:3,running:2,thinking:2};let best=null;
  for(const a of N.state.agents||[]){if((rank[a.status]||0)>(best?rank[best.status]:0)) best=a;}
  return best;
}
function resolve(){
  const s=N.state;
  if(s.hud) return{k:'hud',key:'hud:'+s.hud.kind};
  if(P.toast) return{k:'toast',key:'toast:'+P.toast.tone+':'+P.toast.text};
  if(P.busy) return{k:'busy',key:'busy'};
  if(s.sys.speaking||s.sys.listening) return{k:'voice',key:'voice:'+(s.sys.speaking?'s':'l')};
  const a=topAgent();if(a) return{k:'agent',key:'agent:'+a.id+':'+a.status+':'+a.task,agent:a};
  const m=s.media;if(m&&m.playing&&m.track) return{k:'media',key:'media:'+m.track.title,media:m};
  return{k:'idle',key:'idle:'+(s.sys.focus?'f':'')};
}
const dot=()=>el('span',{class:'dot'});
function ring(a){
  const r=el('span',{class:'ring'});
  r.style.setProperty('--rc','rgb('+(AGENT_COLOR[a.status]||'167,139,250')+')');
  r.style.setProperty('--p',String(a.status==='waiting'?1:(a.progress||.3)));
  if(a.status==='thinking'||a.status==='running') r.dataset.spin='1';
  if(a.status==='waiting') r.dataset.pulse='1';
  return r;
}
function art(t){
  const a=el('span',{class:'art'});
  a.style.setProperty('--h1',t.hue?t.hue[0]:198);a.style.setProperty('--h2',t.hue?t.hue[1]:286);
  if(t.art){a.style.backgroundImage='url("'+t.art+'")';a.dataset.img='1';}
  return a;
}
const eq=()=>el('span',{class:'eq','aria-hidden':'true'},[0,1,2,3].map(()=>el('i')));
const wave=()=>{const w=el('span',{class:'wave','aria-hidden':'true'},[0,1,2,3].map(()=>el('i')));w.style.display='flex';return w;};

function hudIcon(kind,value,extra){
  if(kind==='volume') return value<=0?'moon':'vol';
  if(kind==='brightness') return 'sun';
  if(kind==='battery') return extra&&extra.charging?'bolt':'battery';
  return 'gauge';
}
function hudLabel(kind){
  return kind==='volume'?'Volume':kind==='brightness'?'Luminosità':kind==='battery'?'Batteria':'Sistema';
}
function updateHud(){
  const h=N.state.hud;if(!h) return;
  const bar=R.querySelector('.hudbar');if(bar) bar.style.setProperty('--v',N.clamp(h.value,0,100)+'%');
  const v=R.querySelector('.hudval');if(v) v.textContent=Math.round(h.value);
  const i=L.querySelector('.ic');
  if(i){const want=hudIcon(h.kind,h.value,h.extra);if(i.dataset.n!==want){L.replaceChildren(mkIcon(want));}}
}
function mkIcon(n){const i=icon(n);i.dataset.n=n;return i;}

function render(){
  const r=resolve();
  if(r.k==='hud'&&sig===r.key){updateHud();return;}
  if(r.key===sig) return;
  sig=r.key;mini.dataset.view=r.k;L.replaceChildren();R.replaceChildren();
  let tint='79,216,255';
  switch(r.k){
    case'hud':{
      const h=N.state.hud;txt.textContent=hudLabel(h.kind);
      L.append(mkIcon(hudIcon(h.kind,h.value,h.extra)));
      const bar=el('span',{class:'hudbar'},el('i'));bar.style.setProperty('--v',N.clamp(h.value,0,100)+'%');
      R.append(bar,el('span',{class:'hudval',text:String(Math.round(h.value))}));
      if(h.kind==='battery'&&h.extra&&h.extra.charging) R.append(el('span',{class:'mini-bolt'},icon('bolt')));
      if(h.kind==='volume'&&h.extra&&h.extra.muted) tint='255,92,122';
      break;}
    case'toast':txt.textContent=P.toast.text;L.append(dot());if(P.toast.tone==='error') tint='255,92,122';break;
    case'busy':txt.textContent='Elaborazione…';L.append(dot());tint='255,176,32';break;
    case'voice':txt.textContent=N.state.sys.speaking?'Parlo…':'In ascolto';L.append(dot());R.append(wave());break;
    case'agent':{const a=r.agent;txt.textContent=a.name+' · '+(a.status==='running'&&a.task?a.task:AGENT_LABEL[a.status]||a.status);
      L.append(ring(a));tint=AGENT_COLOR[a.status]||tint;break;}
    case'media':{const t=r.media.track;txt.textContent=t.title+' — '+t.artist;L.append(art(t));
      const e=eq();R.append(e);tint=hslToRgb(t.hue?t.hue[0]:198,80,60).join(',');break;}
    default:txt.textContent='AYKO';L.append(dot());
      if(N.state.sys.focus) R.append(el('span',{class:'mini-focus','aria-label':'Modalità focus attiva'},icon('moon')));
  }
  N.ui.setTint(tint);
  N.ui.fit();
}
P.refresh=render;

/* ---- API per gli altri moduli ---- */
P.showToast=function(text,{tone='info',ttl=0}={}){
  clearTimeout(tToast);P.toast={text:N.clean(text).slice(0,120)||'AYKO',tone};render();
  if(ttl) tToast=setTimeout(P.clearToast,ttl);
};
P.clearToast=function(){clearTimeout(tToast);if(P.toast){P.toast=null;render();}};
P.setBusy=function(v){P.busy=!!v;render();};

N.modules.pill={init(){
  mini=N.$('mini');txt=N.$('miniTxt');L=N.$('pillL');R=N.$('pillR');
  ['state:media','state:agents','state:sys','state:hud'].forEach(e=>N.bus.on(e,render));
  render();
}};
})(window.AykoNotch);
