/* Percorso: assets/ayko_dashboard_hooks.js
 * Iniettato da ayko_app.py (QWebEngineScript, DocumentReady) senza modificare ayko_dashboard.html.
 *  - "Riduci a icona"  -> riduce la finestra Dashboard (il notch torna visibile)
 *  - "Chiudi"          -> nasconde la Dashboard (AYKO resta attivo nel notch)
 *  - "Spegni AYKO"     -> nuovo pulsante, chiede conferma e spegne tutta l'app
 * Usa l'oggetto globale aykoBridge creato dalla dashboard (un solo QWebChannel sul transport). */
(function(){
  'use strict';
  if(window.__aykoDashboardHooks) return;
  window.__aykoDashboardHooks=true;

  function whenBridge(cb,tries){
    if(window.aykoBridge&&typeof window.aykoBridge.requestWindow==='function') return cb(window.aykoBridge);
    if((tries||0)>200) return console.warn('AYKO hooks: bridge non disponibile');
    setTimeout(()=>whenBridge(cb,(tries||0)+1),150);
  }
  function ask(msg){
    if(typeof window.showConfirm==='function') return window.showConfirm(msg);
    return Promise.resolve(window.confirm(msg));
  }
  function mount(){
    const minBtn=document.querySelector('.icon-btn.ghost[aria-label="Riduci a icona"]');
    const closeBtn=document.querySelector('.icon-btn.ghost[aria-label="Chiudi"]');
    const right=document.querySelector('.top-right');
    if(!right) return;

    if(!document.getElementById('aykoPowerBtn')){
      const power=document.createElement('button');
      power.id='aykoPowerBtn';power.type='button';
      power.className='icon-btn';
      power.setAttribute('aria-label','Spegni AYKO');
      power.title='Spegni AYKO';
      power.innerHTML='<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"/></svg>';
      power.style.color='#ff5c7a';
      right.insertBefore(power,minBtn||right.lastElementChild);
      power.addEventListener('click',()=>{
        ask('Spegnere AYKO? Verranno chiusi dashboard, notch e microfono.').then(ok=>{
          if(ok) whenBridge(b=>b.requestWindow('quit'));
        });
      });
    }
    if(minBtn) minBtn.addEventListener('click',()=>whenBridge(b=>b.requestWindow('minimize_dashboard')));
    if(closeBtn) closeBtn.addEventListener('click',()=>whenBridge(b=>b.requestWindow('hide_dashboard')));
  }
  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded',mount); else mount();
})();
