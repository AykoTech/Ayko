/* Percorso: assets/notch/js/bridge.js
 * Collega la UI al backend Python via QWebChannel (oggetto "aykoBridge"). Senza bridge la UI funziona
 * in modalità demo (config.mock) con risposte simulate. */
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
    b.commandReceived.connect(p=>A.onReceived(N.parse(p).text||''));
    b.commandProcessing.connect(()=>A.onProcessing());
    b.commandCompleted.connect(p=>A.onDone(N.parse(p)));
    b.errorOccurred.connect(p=>A.onError(N.parse(p).message));
    b.speaking.connect(()=>{});
    if(b.partialReceived) b.partialReceived.connect(p=>A.onPartial(N.parse(p).text));
    if(b.noticePosted) b.noticePosted.connect(p=>A.onNotice(N.parse(p)));
    if(b.stateChanged) b.stateChanged.connect(p=>A.applySys(N.parse(p)));
    if(b.getState) b.getState(p=>A.applySys(N.parse(p)));
    N.ui.reportNow();
    N.bus.emit('bridge',{connected:true});
  });
}};
})(window.AykoNotch);
