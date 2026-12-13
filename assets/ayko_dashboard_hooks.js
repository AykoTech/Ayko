/* Percorso: assets/ayko_dashboard_hooks.js
 * Iniettato da ayko_app.py (QWebEngineScript, DocumentReady) senza modificare ayko_dashboard.html.
 *  - "Riduci a icona"  -> riduce la finestra Dashboard (il notch torna visibile)
 *  - "Chiudi"          -> nasconde la Dashboard (AYKO resta attivo nel notch)
 *  - "Spegni AYKO"     -> nuovo pulsante, chiede conferma e spegne tutta l'app
 *  - "Diagnostica"     -> nuovo pulsante: stato dei componenti, tool, eventi recenti, copia report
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
  const SVG=p=>'<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+p+'</svg>';
  function iconButton(id,label,svgPath,color){
    const b=document.createElement('button');
    b.id=id;b.type='button';b.className='icon-btn';
    b.setAttribute('aria-label',label);b.title=label;b.innerHTML=SVG(svgPath);
    if(color) b.style.color=color;
    return b;
  }
  const txt=(v,fallback)=>(v===undefined||v===null||v==='')?(fallback||'—'):String(v);

  /* ---- pannello diagnostico (overlay autonomo, stili inline) ---- */
  function renderDiagnostics(report){
    const old=document.getElementById('aykoDiagOverlay');
    if(old) old.remove();
    const ov=document.createElement('div');
    ov.id='aykoDiagOverlay';
    ov.setAttribute('role','dialog');ov.setAttribute('aria-modal','true');ov.setAttribute('aria-label','Diagnostica AYKO');
    ov.style.cssText='position:fixed;inset:0;z-index:200;display:flex;align-items:center;justify-content:center;padding:20px;background:rgba(2,4,10,.72);backdrop-filter:blur(5px)';
    const panel=document.createElement('div');
    panel.style.cssText='width:min(760px,100%);max-height:90vh;overflow:auto;background:#0b1226;border:1px solid rgba(120,170,220,.25);border-radius:16px;padding:18px 20px;color:#eaf3fb;font:13px/1.5 system-ui,sans-serif';
    const el=(tag,css,text)=>{const e=document.createElement(tag);if(css)e.style.cssText=css;if(text!==undefined)e.textContent=text;return e;};
    const h=(t)=>el('div','margin:14px 0 6px;font-size:11px;letter-spacing:.12em;text-transform:uppercase;color:#8ea0b8;font-weight:700',t);
    const row=(k,v,color)=>{const r=el('div','display:flex;justify-content:space-between;gap:12px;padding:3px 0;border-bottom:1px solid rgba(120,170,220,.08)');r.append(el('span','color:#8ea0b8',k),el('span','text-align:right;word-break:break-word'+(color?';color:'+color:''),v));return r;};

    const st=report.state||{},c=report.components||{},llm=c.llm||{},tts=c.tts||{},au=c.audio||{},q=report.queue||{};
    const head=el('div','display:flex;align-items:center;justify-content:space-between;gap:10px');
    head.append(el('b','font-size:16px;letter-spacing:.06em','Diagnostica AYKO'),
                el('span','color:#8ea0b8;font-size:11.5px','attivo da '+Math.round((report.uptime_s||0)/60)+' min'));
    panel.append(head);

    panel.append(h('Stato'));
    panel.append(row('Fase',txt(st.phase)),
      row('LLM',txt(llm.status||st.llm),(llm.status||st.llm)==='ready'?'#34e0a1':'#ffb020'),
      row('Modello',txt(llm.model)+(llm.warm?' (caldo)':'')),
      row('Ultimo interprete',txt(llm.last_source)),
      row('Voce (TTS)',tts.available===false?'non disponibile':(tts.speaking?'sta parlando':'pronta'),tts.available===false?'#ff5c7a':null),
      row('Microfono',au.model_loaded===false?'modello Vosk mancante':(st.listening?'in ascolto':'fermo'),au.model_loaded===false?'#ff5c7a':null),
      row('Coda comandi',txt(q.pending,'0')+' / '+txt(q.max)),
      row('Modalità focus',st.focus?'attiva':'no'),
      row('Errore',txt(st.error,'nessuno'),st.error?'#ff5c7a':null));

    panel.append(h('Strumenti'));
    (report.tools||[]).forEach(t=>panel.append(row(t.name+(t.confirm?' (conferma)':''),t.capability+(t.loaded?'':' · NON caricato'),t.loaded?null:'#ff5c7a')));

    panel.append(h('Eventi recenti'));
    const list=el('div','max-height:220px;overflow:auto;font:12px/1.45 ui-monospace,Consolas,monospace');
    const evs=(report.events||[]).slice().reverse();
    if(!evs.length) list.append(el('div','color:#4d5c72','Nessun evento'));
    evs.forEach(e=>{
      const color=e.level==='error'?'#ff5c7a':(e.level==='warn'?'#ffb020':'#8ea0b8');
      const f=Object.entries(e.fields||{}).map(([k,v])=>k+'='+v).join(' ');
      const d=new Date((e.time||0)*1000);
      list.append(el('div','padding:2px 0;color:'+color,d.toLocaleTimeString('it-IT')+' ['+e.category+'] '+e.message+(f?'  '+f:'')));
    });
    panel.append(list);

    const actions=el('div','display:flex;gap:8px;justify-content:flex-end;margin-top:16px');
    const btn=(label,fn,primary)=>{const b=el('button','padding:8px 14px;border-radius:10px;border:1px solid rgba(120,170,220,.3);background:'+(primary?'#4fd8ff':'rgba(255,255,255,.04)')+';color:'+(primary?'#04121c':'#eaf3fb')+';font-weight:600;cursor:pointer',label);b.type='button';b.addEventListener('click',fn);return b;};
    const copy=btn('Copia report',()=>{
      const json=JSON.stringify(report,null,2);
      (navigator.clipboard&&navigator.clipboard.writeText?navigator.clipboard.writeText(json):Promise.reject()).then(()=>{copy.textContent='Copiato';},()=>{copy.textContent='Copia non riuscita';});
    });
    actions.append(copy,btn('Aggiorna',openDiagnostics),btn('Chiudi',()=>ov.remove(),true));
    panel.append(actions);
    ov.append(panel);
    ov.addEventListener('click',e=>{if(e.target===ov) ov.remove();});
    document.addEventListener('keydown',function onKey(e){if(e.key==='Escape'){ov.remove();document.removeEventListener('keydown',onKey);}});
    document.body.append(ov);
  }
  function openDiagnostics(){
    whenBridge(b=>{
      if(typeof b.getDiagnostics!=='function') return console.warn('AYKO hooks: getDiagnostics non disponibile');
      b.getDiagnostics(raw=>{let r={};try{r=JSON.parse(raw)||{};}catch(e){} renderDiagnostics(r);});
    });
  }

  function mount(){
    const minBtn=document.querySelector('.icon-btn.ghost[aria-label="Riduci a icona"]');
    const closeBtn=document.querySelector('.icon-btn.ghost[aria-label="Chiudi"]');
    const right=document.querySelector('.top-right');
    if(!right) return;
    const anchor=minBtn||right.lastElementChild;

    if(!document.getElementById('aykoDiagBtn')){
      const diag=iconButton('aykoDiagBtn','Diagnostica','<polyline points="3 12 7 12 9 6 13 18 15 12 21 12"/>');
      right.insertBefore(diag,anchor);
      diag.addEventListener('click',openDiagnostics);
    }
    if(!document.getElementById('aykoPowerBtn')){
      const power=iconButton('aykoPowerBtn','Spegni AYKO','<path d="M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"/>','#ff5c7a');
      right.insertBefore(power,anchor);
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
