/* Percorso: assets/notch/js/cards.js
 * N.cards: card contestuali (risposta lunga, errore, conferma, avviso, agente). Compaiono solo se c'è
 * qualcosa da leggere o decidere e si chiudono da sole; il timer si ferma al passaggio del mouse. */
(function(N){'use strict';
const C=N.cards={card:null};
const TTL={result:8000,error:10000,confirm:20000};
let timer=0,left=0,started=0,eCard,eTitle,eBody,eActions;
const {el}=N;

function stop(){clearTimeout(timer);timer=0;}
function start(ms){stop();if(!ms) return;left=ms;started=Date.now();timer=setTimeout(C.hide,ms);}
C.TTL=TTL;
C.hide=function(){stop();C.card=null;if(N.ui.level()==='card') N.ui.setLevel('pill');};
function canShow(c){
  const lv=N.ui.level();
  if(lv==='panel'||lv==='drop') return false;
  if(C.card&&C.card.kind==='confirm'&&c.kind!=='confirm'&&c.tone!=='urgent') return false;   // una domanda aperta non si sovrascrive
  return true;
}
C.show=function(c){
  if(!canShow(c)) return false;
  C.card=c;eCard.dataset.kind=c.kind;eCard.dataset.tone=c.tone||'';
  eTitle.textContent=c.title;eBody.textContent=c.body||'';eBody.hidden=!c.body;
  eActions.replaceChildren(...(c.actions||[]).map(a=>{
    const b=el('button',{type:'button',class:'btn'+(a.primary?' primary':''),text:a.label});
    b.addEventListener('click',e=>{e.stopPropagation();a.onClick();});return b;
  }));
  N.ui.setLevel('card');N.ui.fit();start(c.ttl);
  return true;
};
N.modules.cards={init(){
  eCard=N.$('card');eTitle=N.$('cardTitle');eBody=N.$('cardBody');eActions=N.$('cardActions');
  const close=N.$('cardClose');close.append(N.icon('x'));
  close.addEventListener('click',e=>{e.stopPropagation();C.hide();});
  eCard.addEventListener('click',e=>{if(!e.target.closest('button')) N.ui.expand();});
  eCard.addEventListener('mouseenter',()=>{if(timer){stop();left-=Date.now()-started;}});
  eCard.addEventListener('mouseleave',()=>{if(C.card&&C.card.ttl&&N.ui.level()==='card') start(Math.max(1500,left));});
  N.bus.on('level',({level})=>{if(level==='panel'){stop();C.card=null;}});
}};
})(window.AykoNotch);
