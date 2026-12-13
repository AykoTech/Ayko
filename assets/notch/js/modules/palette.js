/* Percorso: assets/notch/js/modules/palette.js
 * Launcher/palette comandi: mentre scrivi nell'input della Home propone comandi rapidi, strumenti, app,
 * navigazione tra schede e azioni. ↑/↓ selezionano, Invio esegue (senza selezione invia il testo così com'è),
 * Esc chiude l'elenco. La scorciatoia globale (⌥Space) è logica di sistema: qui vale solo Alt+Spazio in finestra. */
(function(N){'use strict';
const P=N.palette={};
const {el,icon}=N;
const {QUICK,TOOLS,TOOL_LABEL,APPS}=N.tools;
let box,input,list=[],sel=-1;

function catalog(){
  const A=N.assistant,out=[];
  for(const[cmd,q]of Object.entries(QUICK)){
    const tool=TOOLS.find(t=>t.id===q.tool);
    out.push({label:q.label,hint:(TOOL_LABEL[q.tool]||'comando'),icon:tool?tool.icon:'spark',run:()=>A.send(cmd)});
  }
  TOOLS.forEach(t=>out.push({label:'Strumento: '+t.title,hint:'strumenti',icon:t.icon,run:()=>A.openTool(t.id)}));
  APPS.forEach(a=>out.push({label:'Apri '+a,hint:'app',icon:'app',run:()=>A.send('open '+a)}));
  [['media','Media','music'],['shelf','Shelf','tray'],['agents','Agenti AI','bot'],['system','Sistema','pulse'],['home','Home','home']]
    .forEach(([id,l,ic])=>out.push({label:'Vai a '+l,hint:'navigazione',icon:ic,run:()=>N.panel.setTab(id)}));
  out.push(
    {label:'Riproduci / Pausa',hint:'media',icon:'play',run:()=>N.providers.media&&N.providers.media.command('toggle')},
    {label:'Brano successivo',hint:'media',icon:'next',run:()=>N.providers.media&&N.providers.media.command('next')},
    {label:'Volume +10',hint:'hud',icon:'vol',run:()=>N.hud.step('volume',10)},
    {label:'Volume −10',hint:'hud',icon:'vol',run:()=>N.hud.step('volume',-10)},
    {label:'Luminosità +10',hint:'hud',icon:'sun',run:()=>N.hud.step('brightness',10)},
    {label:'Modalità focus',hint:'azione',icon:'moon',run:()=>A.setFocus(!A.focus)},
    {label:'Apri Dashboard',hint:'azione',icon:'dash',run:()=>N.call('requestWindow','show_dashboard')},
    {label:'Pulisci chat',hint:'azione',icon:'trash',run:()=>N.$('btnClear').click()});
  return out;
}
function score(q,label){
  const l=label.toLowerCase();
  if(l===q) return 100;
  if(l.startsWith(q)) return 80;
  const i=l.indexOf(q);if(i>=0) return 60-Math.min(i,30);
  const words=q.split(/\s+/).filter(Boolean);
  if(words.length>1&&words.every(w=>l.includes(w))) return 40;
  let k=0;for(const ch of l){if(ch===q[k]) k++;if(k===q.length) return 20;}
  return 0;
}
/* ritorna gli elementi ordinati per pertinenza (max limit) */
P.query=function(text,limit=6){
  const q=N.clean(text).toLowerCase();if(!q) return[];
  return catalog().map(it=>({it,s:score(q,it.label)})).filter(x=>x.s>0)
    .sort((a,b)=>b.s-a.s||a.it.label.localeCompare(b.it.label)).slice(0,limit).map(x=>x.it);
};
function render(){
  box.hidden=!list.length;input.setAttribute('aria-expanded',String(!!list.length));
  box.replaceChildren(...list.map((it,i)=>{
    const b=el('button',{type:'button',class:'pitem',role:'option','aria-selected':String(i===sel)},icon(it.icon),el('b',{text:it.label}),el('small',{text:it.hint}));
    b.addEventListener('click',()=>run(i));return b;
  }));
  N.ui.fit();
}
function close(){list=[];sel=-1;render();}
function run(i){
  const it=list[i];if(!it) return;
  input.value='';close();N.bus.emit('input',{value:''});it.run();
}
P.isOpen=()=>!box.hidden;
P.selected=()=>sel;

N.modules.palette={init(){
  box=N.$('palette');input=N.$('cmd');
  N.bus.on('input',({value})=>{list=P.query(value);sel=-1;render();});
  input.addEventListener('keydown',e=>{
    if(!list.length) return;
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){
      e.preventDefault();sel=e.key==='ArrowDown'?(sel+1)%list.length:(sel<=0?list.length-1:sel-1);render();
    }else if(e.key==='Enter'&&sel>=0){e.preventDefault();e.stopPropagation();run(sel);}
    else if(e.key==='Escape'){e.stopPropagation();close();}
    else if(e.key==='Tab'&&!e.shiftKey){e.preventDefault();sel=sel<0?0:sel;render();}
  });
  box.hidden=true;
}};
})(window.AykoNotch);
