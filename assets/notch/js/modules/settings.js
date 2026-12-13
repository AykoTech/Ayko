/* Percorso: assets/notch/js/modules/settings.js
 * Impostazioni del notch: 14 sezioni, salvataggio con patch annidate, stato hook e canale.
 * I controlli scrivono in `patch`; "Salva" manda solo le differenze al backend. */
(function(N){'use strict';
const S=N.settings={data:{},hooks:[],channel:null,patch:{},dirty:false};
const {el,icon}=N;
let page,body,status,chBox,hookBox;

const SECTIONS=[
  {id:'look',title:'Aspetto',fields:[
    {p:'shape',l:'Forma',t:'select',o:[['notch','Notch'],['pill','Pillola']]},
    {p:'language',l:'Lingua',t:'select',o:[['it','Italiano'],['en','English']]},
    {p:'hover_peek',l:'Peek al passaggio del mouse',t:'bool'},
    {p:'click_out_close',l:'Chiudi cliccando fuori',t:'bool'},
    {p:'demo',l:'Modalità demo',t:'bool'}]},
  {id:'glass',title:'Vetro',fields:[
    {p:'glass.acrylic',l:'Acrylic di Windows (se disponibile)',t:'bool'},
    {p:'glass.blur',l:'Sfocatura CSS di riserva',t:'bool'},
    {p:'glass.refraction',l:'Rifrazione liquida (sperimentale)',t:'bool'},
    {p:'glass.tint',l:'Tinta',t:'select',o:[['auto','Dalla copertina'],['ice','Ghiaccio'],['violet','Viola'],['amber','Ambra']]}]},
  {id:'window',title:'Finestra',fields:[
    {p:'monitor',l:'Monitor',t:'text',ph:'primary oppure 1'},
    {p:'canvas.width',l:'Larghezza canvas',t:'num',min:420,max:1600},
    {p:'canvas.height',l:'Altezza canvas',t:'num',min:420,max:1400},
    {p:'hide_fullscreen',l:'Nascondi in fullscreen (giochi, video)',t:'bool'}]},
  {id:'launcher',title:'Launcher',fields:[
    {p:'launcher.enabled',l:'Abilitato',t:'bool'},
    {p:'launcher.hotkey',l:'Scorciatoia globale',t:'text',ph:'alt+shift+space'},
    {p:'launcher.max_results',l:'Risultati massimi',t:'num',min:3,max:30},
    {p:'launcher.include_uwp',l:'Includi app UWP / Microsoft Store',t:'bool'},
    {p:'launcher.show_recents',l:'Mostra recenti',t:'bool'}]},
  {id:'channel',title:'Canale locale',fields:[
    {p:'channel.enabled',l:'Server HTTP attivo',t:'bool'},
    {p:'channel.port',l:'Porta (solo 127.0.0.1)',t:'num',min:1024,max:65535},
    {p:'channel.sounds',l:'Suono sugli avvisi urgenti',t:'bool'}]},
  {id:'agents',title:'Agenti AI',fields:[
    {p:'agents.enabled',l:'Monitoraggio attivo',t:'bool'},
    {p:'agents.claude_hooks',l:'Hook Claude Code',t:'bool'},
    {p:'agents.codex_hooks',l:'Hook Codex',t:'bool'},
    {p:'agents.opencode_plugin',l:'Plugin OpenCode',t:'bool'},
    {p:'agents.notify_waiting',l:'Avvisa quando serve input',t:'bool'},
    {p:'agents.notify_done',l:'Banner a fine turno',t:'bool'},
    {p:'agents.stale_minutes',l:'Sessione stale dopo (min)',t:'num',min:1,max:240},
    {p:'agents.banner_min_turn_seconds',l:'Banner fine turno solo oltre (s)',t:'num',min:0,max:600}]},
  {id:'media',title:'Media',fields:[
    {p:'media.enabled',l:'Integrazione SMTC',t:'bool'},
    {p:'media.lyrics',l:'Testi sincronizzati',t:'bool'},
    {p:'media.online_lyrics',l:'Cerca testi su LRCLIB',t:'bool'},
    {p:'media.visualizer',l:'Spettro WASAPI loopback',t:'bool'},
    {p:'media.spectrum_bands',l:'Bande dello spettro',t:'num',min:8,max:96}]},
  {id:'hud',title:'HUD',fields:[
    {p:'hud.volume',l:'Volume',t:'bool'},
    {p:'hud.brightness',l:'Luminosità',t:'bool'},
    {p:'hud.battery',l:'Batteria',t:'bool'},
    {p:'hud.ttl_ms',l:'Durata (ms)',t:'num',min:400,max:10000}]},
  {id:'stats',title:'Statistiche',fields:[
    {p:'stats.enabled',l:'Metriche attive',t:'bool'},
    {p:'stats.interval',l:'Intervallo (s)',t:'num',min:1,max:10,step:'0.5'},
    {p:'stats.gpu',l:'Leggi la GPU (nvidia-smi / WMI)',t:'bool'}]},
  {id:'shelf',title:'File Shelf',fields:[
    {p:'shelf.enabled',l:'Abilitato',t:'bool'},
    {p:'shelf.max_items',l:'File massimi',t:'num',min:4,max:64}]},
  {id:'calendar',title:'Calendario',fields:[
    {p:'calendar.enabled',l:'Abilitato',t:'bool'},
    {p:'calendar.ics_sources',l:'Fonti ICS (una per riga: URL o percorso)',t:'lines'},
    {p:'calendar.check_seconds',l:'Controllo promemoria (s)',t:'num',min:5,max:600}]},
  {id:'inbox',title:'Inbox',fields:[
    {p:'inbox.max_items',l:'Notifiche conservate',t:'num',min:10,max:200},
    {p:'inbox.banners',l:'Banner in coda',t:'num',min:1,max:10}]},
  {id:'system',title:'Sistema',fields:[]}
];

function dig(path){return path.split('.').reduce((o,k)=>o&&typeof o==='object'?o[k]:undefined,S.data);}
function put(obj,path,v){const p=path.split('.');let n=obj;for(let i=0;i<p.length-1;i++) n=n[p[i]]=n[p[i]]||{};n[p[p.length-1]]=v;}
function mark(){S.dirty=true;if(status){status.textContent='Modifiche non salvate';status.dataset.dirty='1';}}

function field(f){
  const v=dig(f.p);
  if(f.t==='bool'){
    const input=el('input',{type:'checkbox'});input.checked=!!v;
    input.addEventListener('change',()=>{put(S.patch,f.p,input.checked);mark();});
    return el('label',{class:'setrow chk'},input,el('span',{text:f.l}));
  }
  if(f.t==='select'){
    const sel=el('select',{class:'fin'},(f.o||[]).map(([val,lab])=>el('option',{value:val,text:lab})));
    sel.value=v==null?'':String(v);
    sel.addEventListener('change',()=>{put(S.patch,f.p,sel.value);mark();});
    return el('label',{class:'setrow'},el('span',{text:f.l}),sel);
  }
  if(f.t==='lines'){
    const ta=el('textarea',{class:'fin',rows:'3',placeholder:'https://…/calendar.ics'});
    ta.value=Array.isArray(v)?v.join('\n'):'';
    ta.addEventListener('input',()=>{put(S.patch,f.p,ta.value.split('\n').map(s=>s.trim()).filter(Boolean));mark();});
    return el('label',{class:'setrow wide'},el('span',{text:f.l}),ta);
  }
  if(f.t==='num'){
    const input=el('input',{class:'fin',type:'number',min:f.min,max:f.max,step:f.step||'1'});
    input.value=v==null?'':v;
    input.addEventListener('input',()=>{const n=Number(input.value);put(S.patch,f.p,Number.isFinite(n)?n:0);mark();});
    return el('label',{class:'setrow'},el('span',{text:f.l}),input);
  }
  const input=el('input',{class:'fin',type:'text',placeholder:f.ph||''});
  input.value=v==null?'':String(v);
  input.addEventListener('input',()=>{put(S.patch,f.p,input.value);mark();});
  return el('label',{class:'setrow'},el('span',{text:f.l}),input);
}

function build(){
  if(!body) return;
  body.replaceChildren(...SECTIONS.map(sec=>{
    const box=el('details',{class:'setsec',open:sec.id==='look'||sec.id==='channel'||sec.id==='agents'},
      el('summary',{},icon('settings'),el('b',{text:sec.title}),el('span',{class:'sp'}),el('small',{text:String(sec.fields.length||'')})));
    sec.fields.forEach(f=>box.append(field(f)));
    if(sec.id==='channel'){chBox=el('div',{class:'chbox'});box.append(chBox);renderChannel();}
    if(sec.id==='agents'){hookBox=el('div',{class:'hbox'});box.append(hookBox);renderHooks();}
    if(sec.id==='system') box.append(
      el('div',{class:'setrow'},el('span',{text:'Cartella dati'}),(()=>{const b=el('button',{type:'button',class:'btn',text:'Apri config'});b.addEventListener('click',()=>N.call('openDataFolder'));return b;})()),
      el('div',{class:'setrow'},el('span',{text:'Ripristina default'}),(()=>{const b=el('button',{type:'button',class:'btn danger',text:'Ripristina'});b.addEventListener('click',()=>N.guarded(b,true,()=>{
        if(N.bridge&&N.bridge.resetSettings) N.bridge.resetSettings(p=>{try{S.apply(JSON.parse(p));}catch(e){}});
        else {S.data={};build();}
      }));return b;})()),
      el('div',{class:'setrow'},el('span',{text:'Versione'}),el('code',{text:'AykoNotch 2.0 · GPL-3.0'})));
    return box;
  }));
}

function renderChannel(){
  if(!chBox) return;
  const c=S.info||{};
  chBox.replaceChildren(
    el('div',{class:'setrow'},el('span',{text:'Stato'}),el('b',{class:c.running?'ok':'warn',text:c.running?'In ascolto':'Fermo'})),
    c.port?el('div',{class:'setrow'},el('span',{text:'Endpoint'}),el('code',{text:'http://127.0.0.1:'+c.port+'/v2/notifications'})):null,
    c.token_set||c.token?el('div',{class:'setrow'},el('span',{text:'Token'}),(()=>{const b=el('button',{type:'button',class:'btn',text:'Copia'});b.addEventListener('click',()=>{
      if(N.bridge&&N.bridge.channelInfo) N.bridge.channelInfo(p=>{try{N.call('copyText',(JSON.parse(p)||{}).token||'');N.pill.showToast('Token copiato',{ttl:1800});}catch(e){}});
    });return b;})()):null,
    c.lastError?el('div',{class:'setrow'},el('span',{text:'Ultimo errore'}),el('small',{class:'err',text:c.lastError})):null,
    el('div',{class:'setrow'},el('span',{text:'Nuovo token'}),(()=>{const b=el('button',{type:'button',class:'btn',text:'Rigenera'});b.addEventListener('click',()=>N.guarded(b,true,()=>{
      if(N.bridge&&N.bridge.regenerateToken) N.bridge.regenerateToken(p=>{try{S.info=JSON.parse(p);renderChannel();N.pill.showToast('Token rigenerato',{ttl:2000});}catch(e){}});
    }));return b;})()),
    el('div',{class:'chhint',text:'Discovery: config/notch-channel.json · script: ~/.ayko/bin/ayko-notch-hook.cmd'}));
}
function renderHooks(){
  if(!hookBox) return;
  const labels={'claude-code':'Claude Code','codex':'Codex','opencode':'OpenCode',generic:'Generico'};
  hookBox.replaceChildren(...(S.hookList||[]).map(h=>{
    const state=h.state||'unknown';
    const row=el('div',{class:'hrow'},el('b',{text:labels[h.agent]||h.agent}),el('span',{class:'hstate '+state,text:state}),
      el('small',{text:h.detail||''}),
      (()=>{
        const btn=el('button',{type:'button',class:'btn',text:state==='installed'?'Rimuovi':'Installa'});
        btn.disabled=h.agent==='generic';
        btn.addEventListener('click',()=>{
          const fn=state==='installed'?'hookUninstall':'hookInstall';
          if(N.bridge&&N.bridge[fn]) N.bridge[fn](h.agent,p=>{try{S.hookList=JSON.parse(p);renderHooks();N.pill.showToast('Hook aggiornati',{ttl:2000});}catch(e){}});
        });return btn;
      })());
    return row;
  }));
}

S.apply=function(data){
  if(!data) return;
  S.data=Object.assign({},S.data,data);
  S.dirty=false;
  if(status){status.textContent='Salvato';status.dataset.dirty='0';}
  const island=N.$('island');
  if(island){island.dataset.shape=S.data.shape||'notch';island.dataset.acrylic=S.data.glass&&S.data.glass.acrylic?'1':'0';}
  if(N.ui&&N.ui.fit) N.ui.fit(true);
  build();
};
S.channel=function(info){S.info=info||null;renderChannel();};
S.hooks=function(list){S.hookList=Array.isArray(list)?list:[];renderHooks();};

S.save=function(){
  if(!S.dirty){N.pill.showToast('Nessuna modifica',{ttl:1400});return;}
  if(N.bridge&&N.bridge.setSettings){
    N.bridge.setSettings(JSON.stringify(S.patch),p=>{
      try{S.apply(JSON.parse(p));S.patch={};N.pill.showToast('Impostazioni salvate',{ttl:2000});}catch(e){}
    });
  }else{
    S.data=Object.assign({},S.data);S.patch={};S.dirty=false;
    if(status) status.textContent='Salvato (demo)';
    N.pill.showToast('Salvato in demo',{ttl:1600});
  }
};

N.modules.settings={init(){
  page=document.querySelector('.page[data-page="settings"]');
  status=el('span',{class:'sstatus',text:'Pronto'});
  body=el('div',{class:'setbody'});
  const save=el('button',{type:'button',class:'btn primary',text:'Salva'});
  save.addEventListener('click',S.save);
  page.append(el('div',{class:'sbar'},el('b',{text:'Impostazioni'}),status,el('span',{class:'sp'}),save),body);
  build();
  if(N.boot&&N.boot.settings) S.apply(N.boot.settings);
}};
})(window.AykoNotch);
