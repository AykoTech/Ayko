/* Percorso: assets/notch/js/levels.js
 * N.ui: livelli dell'isola (pill | card | drop | panel), dimensioni elastiche, maschera click-through,
 * effetto "peek" in hover e luce speculare che segue il mouse. */
(function(N){'use strict';
const C=N.ui.C={TOP:6,PILL_H:36,PEEK_W:14,PEEK_H:3,CARD_W:400,MAX_CARD_H:230,DROP_W:360,DROP_H:150,EXP_W:520,MAX_H:520};
let level='pill',peek=false,sizer=null,island,mini,card,view;

/* rettangolo interattivo comunicato a Python (setMask); m = margine extra per l'overshoot della molla */
N.reportRect=(w,h,r,m=0)=>N.call('setInteractiveRect',
  Math.round((innerWidth-w)/2)-m,C.TOP-m,Math.round(w)+2*m,Math.round(h)+2*m,Math.round(r));

const notch=()=>!!island&&island.dataset.shape==='notch';
function sizeFor(){
  if(level==='pill'){const h=C.PILL_H+(peek?C.PEEK_H:0);return[Math.ceil(mini.offsetWidth)+2+(peek?C.PEEK_W:0),h,notch()?Math.min(10,h/2):h/2];}
  if(level==='card') return[C.CARD_W,Math.min(C.MAX_CARD_H,Math.ceil(card.offsetHeight)+2),20];
  if(level==='drop') return[C.DROP_W,C.DROP_H,26];
  return[C.EXP_W,Math.min(C.MAX_H,Math.ceil(view.offsetHeight)+2),notch()?22:26];
}
N.ui.fit=function(instant){if(sizer){const[w,h,r]=sizeFor();sizer.to(w,h,r,instant);}};
N.ui.level=()=>level;
N.ui.reportNow=()=>sizer&&sizer.reportNow();
N.ui.setTint=rgb=>island&&island.style.setProperty('--tint',rgb||'79,216,255');

N.ui.setLevel=function(l){
  if(level===l) return;
  const prev=level;level=l;island.dataset.level=l;
  mini.setAttribute('aria-expanded',String(l==='panel'));
  if(l!=='panel'){
    document.querySelectorAll('[data-armed]').forEach(N.disarm);
    if(document.activeElement&&document.activeElement.blur) document.activeElement.blur();
  }
  N.ui.fit();
  N.bus.emit('level',{level:l,prev});
};
N.ui.expand=function(){N.ui.setLevel('panel');};
N.ui.collapse=function(){
  if(level==='panel'||level==='drop') N.ui.setLevel('pill');
  else if(level==='card') N.cards.hide();
};

N.modules.levels={init(){
  island=N.$('island');mini=N.$('mini');card=N.$('card');view=N.$('view');
  island.dataset.fx=N.config.fx;
  sizer=N.createSizer({island,report:N.reportRect});
  if(typeof ResizeObserver==='function'){const ro=new ResizeObserver(()=>N.ui.fit());[mini,card,view].forEach(e=>ro.observe(e));}
  addEventListener('resize',()=>N.ui.reportNow());

  /* peek: la pillola "si affaccia" al passaggio del mouse */
  mini.addEventListener('pointerenter',()=>{if(level==='pill'){peek=true;N.ui.fit();}});
  mini.addEventListener('pointerleave',()=>{if(peek){peek=false;N.ui.fit();}});
  mini.addEventListener('click',()=>{peek=false;N.ui.expand();});
  mini.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();N.ui.expand();}});

  /* luce speculare: segue il puntatore dentro l'isola (aggiornata al massimo a ogni frame) */
  let pend=false,px=0,py=0;
  island.addEventListener('pointermove',e=>{
    const r=island.getBoundingClientRect();px=e.clientX-r.left;py=e.clientY-r.top;
    if(pend||!r.width) return;pend=true;
    requestAnimationFrame(()=>{pend=false;
      island.style.setProperty('--mx',(px/r.width*100).toFixed(1)+'%');
      island.style.setProperty('--my',(py/r.height*100).toFixed(1)+'%');});
  });
  island.addEventListener('pointerleave',()=>{island.style.setProperty('--mx','50%');island.style.setProperty('--my','0%');});
  N.ui.fit(true);
}};
})(window.AykoNotch);
