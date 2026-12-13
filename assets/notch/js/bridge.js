/* Percorso: assets/notch/js/bridge.js
 * Collega la UI al backend Python (QWebChannel, oggetto "aykoBridge"). Senza bridge la pagina
 * resta in modalità demo con i provider simulati di mock.js. */
(function(N){'use strict';
N.modules.bridge={init(){
  const A=N.assistant;
  if(typeof qt==='undefined'||typeof QWebChannel==='undefined'){
    if(N.config.mock){A.addMsg('system','Modalità demo: nessun backend collegato.');return;}
    A.setState('error');A.addMsg('error','Bridge assente: apri la pagina dall\'app AYKO.');A.toast('bridge assente',{tone:'error'});return;
  }
  new QWebChannel(qt.webChannelTransport,ch=>{
    const b=ch.objects.aykoBridge;
    if(!b){A.setState('error');A.addMsg('error','Bridge non registrato dal backend.');return;}
    N.bridge=b;
    N.bus.emit('bridge',{connected:true});

    /* ---- assistente (segnali storici della dashboard) ---- */
    b.commandReceived.connect(p=>A.onReceived(N.parse(p).text||''));
    b.commandProcessing.connect(()=>A.onProcessing());
    b.commandCompleted.connect(p=>A.onDone(N.parse(p)));
    b.errorOccurred.connect(p=>A.onError(N.parse(p).message));
    b.speaking.connect(()=>{});
    if(b.partialReceived) b.partialReceived.connect(p=>A.onPartial(N.parse(p).text));
    if(b.noticePosted) b.noticePosted.connect(p=>A.onNotice(N.parse(p)));
    if(b.stateChanged) b.stateChanged.connect(p=>A.applySys(N.parse(p)));
    if(b.getState) b.getState(p=>A.applySys(N.parse(p)));

    /* ---- segnali del notch ---- */
    const on=(sig,fn)=>{if(b[sig]) b[sig].connect(fn);};
    on('mediaChanged',p=>{const m=N.parse(p);N.setState('media',m&&m.track?m:null);});
    on('agentsChanged',p=>N.setState('agents',N.parse(p)||[]));
    on('inboxChanged',p=>N.inbox&&N.inbox.apply(N.parse(p)||[]));
    on('bannerChanged',p=>N.inbox&&N.inbox.banner(N.parse(p)));
    on('shelfChanged',p=>N.shelf&&N.shelf.apply(N.parse(p)||[]));
    on('metricsChanged',p=>N.setState('system',N.normSystem(N.parse(p))));
    on('hudShown',p=>{const h=N.parse(p);if(h&&h.kind) N.hud.show(h.kind,h.value,h);});
    on('calendarChanged',p=>N.calendar&&N.calendar.apply(N.parse(p)));
    on('settingsChanged',p=>N.settings&&N.settings.apply(N.parse(p)));
    on('channelStatus',p=>N.settings&&N.settings.channel(N.parse(p)));
    on('toastRequested',p=>{const t=N.parse(p);A.toast(t.text||'',{tone:t.tone||'info',ttl:t.ttl||3000});});
    on('externalDrag',p=>N.shelf&&N.shelf.setDragging(String(p)==='1'));
    on('windowBlurred',()=>{
      if(N.ui.level()==='panel'&&!A.pinned&&!A.busy&&!N.state.shelf.dragging) N.ui.collapse();
    });
    on('hotkeyPressed',()=>N.launcher&&N.launcher.toggle());
    on('launcherResults',p=>N.launcher&&N.launcher.results(N.parse(p)));

    /* ---- provider reali: solo se il backend espone bootstrap (versione notch) ---- */
    const real=typeof b.bootstrap==='function';
    if(real){
    N.providers.media={
      _levels:new Array(48).fill(0),
      command(c,a){N.call('mediaCommand',c,typeof a==='number'?a:0);},
      getLevels(n){const src=this._levels;const out=new Array(n);for(let i=0;i<n;i++) out[i]=src[Math.min(src.length-1,Math.floor(i*src.length/n))]||0;return out;}
    };
    N.providers.agents={command:(id,a)=>N.call('agentAction',id,a)};
    N.providers.system={start:()=>N.call('setMetricsActive',true),stop:()=>N.call('setMetricsActive',false)};
    N.providers.calendar=true;
    }

    /* livelli dello spettro: polling solo con la scheda Media visibile */
    let levelTimer=0;
    const poll=()=>{
      if(!real) return;
      if(!(N.ui.level()==='panel'&&N.panel.tab==='media')) return;
      try{b.mediaLevels(48,arr=>{try{N.providers.media._levels=JSON.parse(arr)||[];}catch(e){}});}catch(e){}
    };
    const sync=()=>{clearInterval(levelTimer);levelTimer=0;if(N.ui.level()==='panel'&&N.panel.tab==='media') levelTimer=setInterval(poll,70);};
    N.bus.on('tab',sync);N.bus.on('level',sync);

    if(typeof b.bootstrap==='function'){
      b.bootstrap(payload=>{
        let boot={};try{boot=JSON.parse(payload)||{};}catch(e){boot={};}
        N.boot=boot;
        if(boot.settings) N.settings.apply(boot.settings);
        if(boot.state) A.applySys(boot.state);
        if(boot.media) N.setState('media',boot.media);
        if(Array.isArray(boot.agents)) N.setState('agents',boot.agents);
        if(Array.isArray(boot.inbox)&&N.inbox) N.inbox.apply(boot.inbox);
        if(boot.banner&&N.inbox) N.inbox.banner(boot.banner);
        if(Array.isArray(boot.shelf)&&N.shelf) N.shelf.apply(boot.shelf);
        if(boot.metrics) N.setState('system',N.normSystem(boot.metrics));
        if(boot.calendar&&N.calendar) N.calendar.apply(boot.calendar);
        if(boot.channel&&N.settings) N.settings.channel(boot.channel);
        if(boot.hooks&&N.settings) N.settings.hooks(boot.hooks);
        N.config.mock=false;
        N.bus.emit('bootstrap',boot);
        N.ui.reportNow();
      });
    }
  });
}};
})(window.AykoNotch);
