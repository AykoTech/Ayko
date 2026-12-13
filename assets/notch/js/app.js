/* Percorso: assets/notch/js/app.js
 * Avvio: inizializza i moduli nell'ordine corretto e registra le scorciatoie valide con la finestra a fuoco.
 * La hotkey globale Alt+Shift+Space è registrata da Qt; Alt+Spazio qui è solo il fallback in pagina. */
(function(N){'use strict';
const ORDER=['levels','pill','cards','panel','palette','assistant','hud','media','agents','shelf','system','inbox','calendar','launcher','settings','demo','mock','bridge'];
N.start=function(){
  ORDER.forEach(name=>{
    const m=N.modules[name];
    if(m&&m.init){try{m.init();}catch(e){console.error('[notch] init',name,e);}}
  });
  const A=N.assistant;

  addEventListener('keydown',e=>{
    if(e.key==='Escape'){N.ui.collapse();return;}
    if(e.altKey&&e.code==='Space'){e.preventDefault();N.launcher&&N.launcher.toggle();return;}   // fallback locale della hotkey globale
    if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
      e.preventDefault();N.ui.expand();N.panel.setTab('home');setTimeout(()=>N.$('cmd').focus(),60);return;}
    if((e.ctrlKey||e.metaKey)&&e.key===','){e.preventDefault();N.ui.expand();N.panel.setTab('settings');return;}
    if(e.altKey&&/^[1-9]$/.test(e.key)&&N.ui.level()==='panel'){
      const tabs=N.panel.tabs.filter(t=>!t.hidden);const t=tabs[+e.key-1];if(t){e.preventDefault();N.panel.setTab(t.id);}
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
