/* Percorso: assets/notch/js/modules/assistant.js
 * Modulo Assistente (scheda Home): chat, invio comandi, suggerimenti contestuali, catalogo strumenti,
 * microfono/focus/pin/spegni e presentazione dei risultati (pillola, card o chat). */
(function(N){'use strict';
const A=N.assistant={busy:false,listening:false,pinned:false,focus:false,lastSent:'',llm:'unknown'};
const CFG={TOAST_MS:4000,BUSY_MS:45000,LOG_MAX:40,HIST_MAX:20,SUGG_MAX:5,SHORT_MAX:90,USAGE_KEY:'ayko-notch-usage'};
const STATE_LABEL={idle:'Pronto',received:'Ricevuto',processing:'Elaborazione…',ok:'Fatto',error:'Errore'};
const LLM_LABEL={offline:'LLM offline',model_missing:'Modello LLM mancante'};
const {el,clean,icon}=N;
const {QUICK,TOOLS,TOOL_LABEL}=N.tools;
let island,statusTxt,log,cmd,cmdForm,sugg,more,chips,toolBox,view,
    btnMic,btnFocus,btnPin,tBusy=0,tIdle=0,activeTool=null,activeForm=0,moreOpen=false,hist=[],hIdx=-1;

/* ==================== stato visivo ==================== */
function idleLabel(){return N.state.sys.listening?'In ascolto':(LLM_LABEL[N.state.sys.llm]||STATE_LABEL.idle);}
function setState(s){island.dataset.state=s;statusTxt.textContent=s==='idle'?idleLabel():STATE_LABEL[s]||s;}
A.setState=setState;
function toast(text,opts){N.pill.showToast(text,opts);}
A.toast=toast;
function scheduleIdle(){
  clearTimeout(tIdle);
  tIdle=setTimeout(()=>{if(A.busy) return;setState('idle');N.pill.clearToast();},CFG.TOAST_MS);
}
function setBusy(v){
  A.busy=v;island.classList.toggle('busy',v);N.pill.setBusy(v);clearTimeout(tBusy);
  if(v) tBusy=setTimeout(()=>{A.busy=false;island.classList.remove('busy');N.pill.setBusy(false);setState('error');
    addMsg('error','Nessuna risposta dal backend (timeout).');scheduleIdle();},CFG.BUSY_MS);
}
A.setBusy=setBusy;

/* ==================== chat ==================== */
function addMsg(role,text,tool,actions){
  const m=el('div',{class:'msg '+role},el('span',{text:String(text)}));
  if(tool&&tool!=='unknown'&&tool!=='none') m.append(el('span',{class:'mtag',text:tool}));
  if(actions&&actions.length){
    m.append(el('div',{class:'macts'},actions.map(([label,command,primary])=>{
      const b=el('button',{type:'button',class:'btn'+(primary?' primary':''),text:label});
      b.addEventListener('click',()=>{b.parentElement.querySelectorAll('button').forEach(x=>x.disabled=true);send(command);});
      return b;
    })));
  }
  log.hidden=false;log.append(m);
  while(log.children.length>CFG.LOG_MAX) log.removeChild(log.firstChild);
  log.scrollTop=log.scrollHeight;
}
A.addMsg=addMsg;

/* ==================== invio comandi ==================== */
function send(text,confirmed){
  text=clean(text);
  if(!text) return false;
  if(A.busy) return false;
  A.lastSent=text;hist.push(text);if(hist.length>CFG.HIST_MAX) hist.shift();hIdx=-1;
  if(!N.bridge){
    if(!N.config.mock){addMsg('system','Backend non collegato.');return false;}
    addMsg('user',text);setState('processing');setBusy(true);mockReply(text);return true;   // modalità demo
  }
  addMsg('user',text);setState('processing');setBusy(true);
  try{(confirmed&&N.bridge.processTextCommandConfirmed?N.bridge.processTextCommandConfirmed:N.bridge.processTextCommand)(text);}
  catch(err){setBusy(false);setState('error');addMsg('error','Invio fallito: '+err);scheduleIdle();return false;}
  return true;
}
A.send=send;
function mockReply(text){
  setTimeout(()=>{
    if(/^(close|chiudi)\b/i.test(text)) onDone({success:true,needs_confirmation:true,tool:'close_app',result:"Vuoi chiudere "+text.split(/\s+/)[1]+"? Di' sì o no."});
    else if(/^(sì|si|yes)$/i.test(text)) onDone({success:true,tool:'close_app',result:'Fatto (demo).'});
    else if(/^(no)$/i.test(text)) onDone({success:true,tool:'none',result:'Annullato.'});
    else if(/volume\s+(\d+)/i.test(text)) onDone({success:true,tool:'volume_control',result:'Volume set to '+text.match(/volume\s+(\d+)/i)[1]});
    else onDone({success:true,tool:'demo',result:'Demo: ricevuto «'+text+'». Nessun backend collegato.'});
  },500);
}
A.answer=function(text){N.cards.hide();send(text);};

/* ==================== risultati ==================== */
function presentResult(r){
  const ok=!!r.success,txt=String(r.result||(ok?'Fatto.':'Errore'));
  const first=txt.split('\n')[0],isShort=!txt.includes('\n')&&txt.length<=CFG.SHORT_MAX;
  const panel=N.ui.level()==='panel';
  if(r.needs_confirmation){
    addMsg('assistant',txt,r.tool,panel?[['Sì','sì',true],['No','no']]:null);
    setState('received');toast(first);
    N.cards.show({kind:'confirm',title:'Conferma',body:txt,ttl:N.cards.TTL.confirm,
      actions:[{label:'Sì',primary:true,onClick:()=>A.answer('sì')},{label:'No',onClick:()=>A.answer('no')}]});
    return;
  }
  addMsg(ok?'assistant':'error',txt,r.tool);
  setState(ok?'ok':'error');toast(first,{tone:ok?'info':'error'});scheduleIdle();
  if(ok&&r.tool==='volume_control'){const m=txt.match(/(\d{1,3})/);if(m) N.hud.show('volume',+m[1]);}   // HUD sul volume
  if(panel) return;
  if(!ok) N.cards.show({kind:'error',title:'Errore',body:txt,ttl:N.cards.TTL.error,actions:[{label:'Dettagli',onClick:N.ui.expand}]});
  else if(!isShort) N.cards.show({kind:'result',title:TOOL_LABEL[r.tool]||'Risposta',body:txt,ttl:N.cards.TTL.result,
    actions:[{label:'Leggi tutto',onClick:N.ui.expand},{label:'Dashboard',onClick:()=>N.call('requestWindow','show_dashboard')}]});
}
function onDone(r){setBusy(false);presentResult(r);}
A.onDone=onDone;
A.onProcessing=()=>{setBusy(true);setState('processing');};
A.onReceived=text=>{
  if(text===A.lastSent){A.lastSent='';return;}
  addMsg('user','🎙 '+text);setState('received');toast('› '+text);
};
A.onError=message=>onDone({success:false,result:message||'Errore backend'});
A.onPartial=text=>{
  if(text&&N.ui.level()==='pill'&&!A.busy){setState('received');toast('🎙 '+text);scheduleIdle();}
};
A.onNotice=function(n){
  const urgent=n.level==='urgent',acts=n.actions||[];
  if(N.ui.level()==='panel'){
    addMsg('system',n.title+(n.body?' — '+n.body:''),null,acts.map(a=>[a.label,a.command]));return;
  }
  const shown=N.cards.show({kind:'notice',tone:n.level||'info',title:n.title,body:n.body,ttl:(n.ttl_s||8)*1000,
    actions:acts.map(a=>({label:a.label,onClick:()=>A.answer(a.command)}))});
  if(!shown&&urgent) addMsg('system',n.title+(n.body?' — '+n.body:''));
};
/* stato reale: ascolto, voce, focus, LLM (dal backend o dalla demo) */
A.applySys=function(st){
  if(!st) return;
  N.setState('sys',{listening:!!st.listening,speaking:!!st.speaking,focus:!!st.focus,llm:st.llm||'unknown',confirm:st.confirm||''});
};
function onSys(s){
  A.listening=s.listening;A.focus=s.focus;A.llm=s.llm;
  island.dataset.listen=s.listening?'1':'0';island.dataset.speak=s.speaking?'1':'0';island.dataset.focus=s.focus?'1':'0';
  btnMic.setAttribute('aria-pressed',String(s.listening));btnFocus.setAttribute('aria-pressed',String(s.focus));
  if(!A.busy&&island.dataset.state==='idle') setState('idle');
}

/* ==================== suggerimenti contestuali ==================== */
/* Più usati (persistiti) + default in base all'ora; ogni comando rapido usato rafforza il suggerimento. */
function usage(){try{return JSON.parse(N.storage.get(CFG.USAGE_KEY)||'{}')||{};}catch(e){return {};}}
function bumpUsage(c){const u=usage();u[c]=(u[c]||0)+1;N.storage.set(CFG.USAGE_KEY,JSON.stringify(u));}
function defaultCommands(){
  const h=new Date().getHours(),morning=h>=5&&h<12;
  const base=['what time is it',"what's on my screen",'any unread emails',"what's on my calendar today",'what did i do earlier'];
  return morning?['any unread emails',"what's on my calendar today",'what time is it',"what's on my screen",'what did i do earlier']:base;
}
function suggestions(){
  const u=usage();
  const out=Object.keys(u).filter(c=>QUICK[c]&&!QUICK[c].confirm).sort((a,b)=>u[b]-u[a]).slice(0,3);
  defaultCommands().forEach(c=>{if(out.length<CFG.SUGG_MAX&&!out.includes(c)) out.push(c);});
  return out;
}
function runQuick(command,button){
  const q=QUICK[command]||{};
  N.guarded(button,q.confirm,()=>{if(send(command,!!q.confirm)) bumpUsage(command);});
}
A.runQuick=runQuick;
function renderSuggestions(){
  const btns=suggestions().map(c=>{
    const b=el('button',{type:'button',class:'btn',text:(QUICK[c]||{}).label||c});
    b.addEventListener('click',()=>runQuick(c,b));return b;
  });
  const moreBtn=el('button',{type:'button',class:'btn more','aria-expanded':String(moreOpen),text:moreOpen?'Altro ▴':'Altro ▾'});
  moreBtn.addEventListener('click',toggleMore);
  sugg.replaceChildren(...btns,moreBtn);
}
function toggleMore(){
  moreOpen=!moreOpen;more.hidden=!moreOpen;view.classList.toggle('more-open',moreOpen);
  if(!moreOpen){activeTool=null;renderTool();}
  renderSuggestions();
}
A.openTool=function(id){
  N.panel.setTab('home');
  if(!moreOpen) toggleMore();
  if(activeTool!==id){activeTool=id;activeForm=0;renderTool();}
};

/* ==================== catalogo strumenti (dietro "Altro") ==================== */
function buildChips(){
  chips.replaceChildren(...TOOLS.map(t=>{
    const b=el('button',{class:'chip',type:'button','data-tool':t.id,'aria-pressed':'false',title:t.title},icon(t.icon),el('span',{text:t.label}));
    b.addEventListener('click',()=>{activeTool=(activeTool===t.id)?null:t.id;activeForm=0;renderTool();});
    return b;
  }));
}
function renderTool(){
  chips.querySelectorAll('.chip').forEach(c=>c.setAttribute('aria-pressed',String(c.dataset.tool===activeTool)));
  view.classList.toggle('tool-open',!!activeTool);
  const t=TOOLS.find(x=>x.id===activeTool);
  if(!t){toolBox.hidden=true;toolBox.replaceChildren();return;}
  toolBox.hidden=false;
  const parts=[el('div',{class:'thead'},el('b',{text:t.title}),t.note?el('span',{class:'tnote',text:t.note}):null)];
  if(t.quick&&t.quick.length){
    parts.push(el('div',{class:'quick'},t.quick.map(q=>{
      const b=el('button',{type:'button',class:'btn',text:q.label});
      b.addEventListener('click',()=>runQuick(q.cmd,b));return b;
    })));
  }
  if(t.forms.length>1){
    parts.push(el('div',{class:'seg',role:'tablist'},t.forms.map((f,i)=>{
      const b=el('button',{type:'button',role:'tab','aria-pressed':String(i===activeForm),text:f.tab});
      b.addEventListener('click',()=>{activeForm=i;renderTool();});return b;
    })));
  }
  if(t.forms.length) parts.push(buildForm(t.forms[activeForm]));
  toolBox.replaceChildren(...parts);
}
function buildForm(f){
  const form=el('form',{class:'tform',novalidate:true,autocomplete:'off'});
  const ctl={};
  f.fields.forEach(fd=>{
    const type=fd.type||'text';let input;
    if(type==='textarea') input=el('textarea',{class:'fin',maxlength:fd.max,placeholder:fd.ph});
    else if(type==='select') input=el('select',{class:'fin'},fd.options.map(([v,l])=>el('option',{value:v,text:l})));
    else{
      input=el('input',{class:type==='range'||type==='checkbox'?null:'fin',type,placeholder:fd.ph,maxlength:fd.max,
        min:fd.min,max:type==='number'||type==='range'?fd.max:null,step:fd.step,list:fd.list?'dl-'+fd.name:null});
      if(type==='checkbox') input.checked=!!fd.value;
    }
    if(fd.value!=null&&type!=='checkbox') input.value=fd.value;
    ctl[fd.name]=input;
    let row;
    if(type==='range'){
      const out=el('output',{text:fd.value+'%'});
      input.addEventListener('input',()=>{out.textContent=input.value+'%';});
      row=el('label',{class:'frow'},el('span',{text:fd.label}),el('div',{class:'rng'},input,out));
    }else if(type==='checkbox') row=el('label',{class:'frow chk'},input,el('span',{text:fd.label}));
    else row=el('label',{class:'frow'},el('span',{text:fd.label}),input);
    if(fd.list) row.append(el('datalist',{id:'dl-'+fd.name},fd.list.map(v=>el('option',{value:v}))));
    form.append(row);
  });
  if(f.note) form.append(el('div',{class:'tnote',text:f.note}));
  const err=el('div',{class:'ferr',role:'alert'});
  const btn=el('button',{type:'submit',class:'btn primary',text:f.submit});
  form.append(err,el('div',{class:'quick'},btn));
  form.addEventListener('submit',e=>{
    e.preventDefault();err.textContent='';
    const v={};
    for(const fd of f.fields){
      const type=fd.type||'text',input=ctl[fd.name];
      let val=type==='checkbox'?input.checked:clean(input.value);
      if(type==='number'||type==='range'){
        val=Math.max(fd.min??0,Math.min(fd.max??1e6,parseInt(val,10)));
        if(Number.isNaN(val)){if(fd.req){err.textContent=fd.label+': valore richiesto';return;}val=fd.value;}
      }
      if(fd.req&&type!=='checkbox'&&val===''){err.textContent=fd.label+': campo obbligatorio';return;}
      if(fd.pattern&&val&&!fd.pattern.test(val)){err.textContent=fd.err||fd.label+' non valido';return;}
      const msg=fd.validate&&val?fd.validate(val):'';
      if(msg){err.textContent=msg;return;}
      v[fd.name]=val;
    }
    N.guarded(btn,f.confirm,()=>{if(send(f.build(v),!!f.confirm)&&f.fields.some(x=>x.type==='textarea'||x.name==='query')) form.reset();});
  });
  return form;
}

/* ==================== microfono / focus / pin ==================== */
A.setListening=function(v){
  if(!N.bridge){
    if(N.config.mock){N.setState('sys',{listening:v});return;}
    addMsg('system','Backend non collegato.');return;
  }
  if(v){
    N.bridge.startListening();
    setTimeout(()=>{if(!A.listening) addMsg('error','Microfono non avviato: controlla modello Vosk e log.');
      else addMsg('system','Microfono attivo: di\' "AYKO" + comando.');},1500);
  }else N.bridge.stopListening();
};
A.setFocus=function(v){
  if(N.bridge&&N.bridge.setFocusMode) N.bridge.setFocusMode(v);
  else if(N.config.mock) N.setState('sys',{focus:v});
};
A.setPinned=function(v){A.pinned=v;btnPin.setAttribute('aria-pressed',String(v));N.storage.set('ayko-notch-pin',v?'1':'0');};

N.modules.assistant={init(){
  island=N.$('island');statusTxt=N.$('statusTxt');log=N.$('log');cmd=N.$('cmd');cmdForm=N.$('cmdForm');sugg=N.$('sugg');
  more=N.$('more');chips=N.$('chips');toolBox=N.$('tool');view=N.$('view');
  btnMic=N.$('btnMic');btnFocus=N.$('btnFocus');btnPin=N.$('btnPin');
  [['btnMic','mic'],['btnDash','dash'],['btnFocus','moon'],['btnPin','pin'],['btnClear','trash'],['btnQuit','power'],['btnClose','up'],['send','send']]
    .forEach(([id,i])=>N.$(id).append(icon(i)));

  cmdForm.addEventListener('submit',e=>{e.preventDefault();if(send(cmd.value)){cmd.value='';N.bus.emit('input',{value:''});}});
  cmd.addEventListener('input',()=>N.bus.emit('input',{value:cmd.value}));
  cmd.addEventListener('keydown',e=>{
    if(e.defaultPrevented||(e.key!=='ArrowUp'&&e.key!=='ArrowDown')) return;
    e.preventDefault();
    if(!hist.length) return;
    hIdx=e.key==='ArrowUp'?(hIdx<0?hist.length-1:Math.max(0,hIdx-1)):(hIdx<0?-1:hIdx+1);
    cmd.value=(hIdx>=0&&hIdx<hist.length)?hist[hIdx]:'';
    if(hIdx>=hist.length) hIdx=-1;
  });
  N.$('btnClear').addEventListener('click',()=>{log.replaceChildren();log.hidden=true;});
  N.$('btnMic').addEventListener('click',()=>A.setListening(!A.listening));
  N.$('btnDash').addEventListener('click',()=>{if(N.bridge) N.call('requestWindow','show_dashboard'); else addMsg('system','Backend non collegato.');});
  btnFocus.addEventListener('click',()=>A.setFocus(!A.focus));
  btnPin.addEventListener('click',()=>A.setPinned(!A.pinned));
  const quit=N.$('btnQuit');
  quit.addEventListener('click',()=>N.guarded(quit,true,()=>{
    if(A.listening) N.call('stopListening');
    if(N.bridge) (N.bridge.requestWindow?N.bridge.requestWindow('quit'):N.call('quitApp'));
  }));
  N.$('btnClose').addEventListener('click',N.ui.collapse);

  buildChips();renderSuggestions();A.setPinned(N.storage.get('ayko-notch-pin')==='1');
  N.bus.on('state:sys',onSys);
  N.bus.on('level',({level})=>{if(level==='panel'){renderSuggestions();setTimeout(()=>{if(N.ui.level()==='panel'&&N.panel.tab==='home') cmd.focus();},80);}});
}};
})(window.AykoNotch);
