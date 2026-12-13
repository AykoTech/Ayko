/* Percorso: assets/notch/js/app.js
 * Avvio: inizializza i moduli nell'ordine corretto e registra le scorciatoie valide con la finestra a fuoco. */
(function(N){'use strict';
const ORDER=['levels','pill','cards','panel','palette','assistant','hud','media','agents','shelf','system','demo','mock','bridge'];
N.start=function(){
  ORDER.forEach(name=>{
    const m=N.modules[name];
    if(m&&m.init){try{m.init();}catch(e){console.error('[notch] init',name,e);}}
  });
  const A=N.assistant;

  addEventListener('keydown',e=>{
    if(e.key==='Escape'){N.ui.collapse();return;}
    if(e.altKey&&e.code==='Space'){e.preventDefault();N.ui.level()==='panel'?N.ui.collapse():N.ui.expand();return;}   // stand-in del ⌥Space globale
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
      e.preventDefault();N.ui.expand();N.panel.setTab('home');setTimeout(()=>N.$('cmd').focus(),60);return;}
    if(e.altKey&&/^[1-6]$/.test(e.key)&&N.ui.level()==='panel'){
      const t=N.panel.tabs[+e.key-1];if(t){e.preventDefault();N.panel.setTab(t.id);}
    }
  });
  /* il pannello si chiude quando perde il focus (se non fissato, non occupato e senza trascinamento) */
  addEventListener('blur',()=>{
    if(N.ui.level()==='panel'&&!A.pinned&&!A.busy&&!N.state.shelf.dragging) N.ui.collapse();
  });
  N.bus.emit('ready',{});
};
N.start();
})(window.AykoNotch);
