/* Percorso: assets/notch/js/tools.js
 * Catalogo strumenti dell'assistente (1 voce = 1 Tool Python). cmd/build producono testo naturale:
 * passa sempre da LLM -> Parser -> Core -> Tool. Solo dati: nessun accesso al DOM. */
(function(N){'use strict';
const APP_RE=/^\w[\w .+\-]{0,63}$/;
const APPS=['chrome','firefox','vscode','spotify','discord','notepad'];
const SITES=['youtube.com','github.com','google.com'];

/* ==================== STRUMENTI (1 voce = 1 Tool Python) ==================== */
/* cmd/build producono testo naturale: passa sempre da LLM -> Parser -> Core -> Tool. */
const urlCheck=v=>/^[a-z][a-z0-9+.\-]*:\/\//i.test(v)&&!/^https?:\/\//i.test(v)?'Solo http/https':'';
const appField={name:'app',label:'Applicazione',ph:'es. chrome',req:true,list:APPS,pattern:APP_RE,err:'Nome non valido'};
const TOOLS=[
 {id:'open_app',label:'Apri',icon:'app',title:'Apri applicazione',
  quick:APPS.map(a=>({label:a,cmd:'open '+a})),
  forms:[{submit:'Apri',fields:[appField],build:v=>'open '+v.app}]},
 {id:'close_app',label:'Chiudi',icon:'closeapp',title:'Chiudi applicazione',note:'Chiusura forzata',
  forms:[{submit:'Chiudi',confirm:true,fields:[appField],build:v=>'close '+v.app}]},
 {id:'system_info',label:'Sistema',icon:'sys',title:'Info di sistema',
  quick:[{label:'Ora',cmd:'what time is it'},{label:'Data',cmd:"what is today's date"},{label:'CPU',cmd:'cpu usage'},
         {label:'Memoria',cmd:'memory usage'},{label:'Batteria',cmd:'battery status'}],forms:[]},
 {id:'volume_control',label:'Volume',icon:'vol',title:'Volume',
  quick:[{label:'Muto',cmd:'volume 0'},{label:'30%',cmd:'volume 30'},{label:'60%',cmd:'volume 60'},{label:'100%',cmd:'volume 100'}],
  forms:[{submit:'Imposta',fields:[{name:'level',label:'Livello',type:'range',min:0,max:100,step:5,value:50}],build:v=>'volume '+v.level}]},
 {id:'web_search',label:'Web',icon:'web',title:'Cerca sul web',
  forms:[{submit:'Cerca',fields:[{name:'query',label:'Ricerca',ph:'cosa cerchi?',req:true,max:200}],build:v=>'search '+v.query}]},
 {id:'open_url',label:'URL',icon:'url',title:'Apri sito',
  quick:SITES.map(s=>({label:s,cmd:'open url '+s})),
  forms:[{submit:'Apri',fields:[{name:'url',label:'Indirizzo',ph:'example.com',req:true,max:300,validate:urlCheck}],build:v=>'open url '+v.url}]},
 {id:'memory',label:'Storico',icon:'history',title:'Storico comandi',
  quick:[{label:'Recenti',cmd:'what did i do earlier'},{label:'Statistiche',cmd:'show my command stats'},
         {label:'Più usati',cmd:'show most used commands'},{label:'Cancella',cmd:'clear command history',confirm:true}],forms:[]},
 {id:'suggest',label:'Aiuto',icon:'suggest',title:'Suggerimenti',
  quick:[{label:'Cosa posso dire',cmd:'what can I say'}],
  forms:[{submit:'Suggerisci',fields:[{name:'q',label:'Comando simile a',ph:'es. open chorme',req:true,max:100}],build:v=>'suggest commands similar to '+v.q}]},
 {id:'context_awareness',label:'Schermo',icon:'screen',title:'Contesto schermo',note:'Cattura locale, non salvata',
  quick:[{label:'Cosa vedo',cmd:"what's on my screen"},{label:'App attiva',cmd:'which app is open'}],forms:[]},
 {id:'google',label:'Google',icon:'mail',title:'Gmail e Calendario',
  quick:[{label:'Non lette',cmd:'any unread emails'},{label:'Agenda oggi',cmd:"what's on my calendar today"},
         {label:'Agenda domani',cmd:"what's on my calendar tomorrow"},{label:'Stato',cmd:'google status'}],
  forms:[
   {tab:'Posta',submit:'Mostra',fields:[{name:'n',label:'Quante',type:'number',min:1,max:20,value:5},
     {name:'unread',label:'Solo non lette',type:'checkbox',value:true}],
    build:v=>`show last ${v.n} ${v.unread?'unread ':''}emails`},
   {tab:'Leggi',submit:'Leggi',fields:[{name:'n',label:"N° email (dall'ultimo elenco)",type:'number',min:1,max:20,value:1,req:true}],
    build:v=>`read email number ${v.n}`},
   {tab:'Bozza',submit:'Salva bozza',note:'Salva solo in Bozze: non invia nulla',
    fields:[{name:'to',label:'Destinatario',ph:'nome@email.com',req:true,max:120},
            {name:'subject',label:'Oggetto',req:true,max:150},
            {name:'body',label:'Testo',type:'textarea',req:true,max:1000}],
    build:v=>`write to ${v.to} subject ${v.subject} text ${v.body}`},
   {tab:'Agenda',submit:'Mostra',fields:[{name:'d',label:'Data (vuoto = oggi)',type:'date'}],
    build:v=>v.d?`what's on my calendar on ${v.d}`:"what's on my calendar today"},
   {tab:'Libero?',submit:'Verifica',
    fields:[{name:'time',label:'Ora',type:'time',req:true},
            {name:'day',label:'Giorno',type:'select',options:[['today','Oggi'],['tomorrow','Domani']]}],
    build:v=>`am i free ${v.day==='tomorrow'?'tomorrow ':''}at ${v.time}`}
  ]}
];
/* indice dei comandi rapidi: etichetta, strumento, conferma richiesta */
const QUICK={};
TOOLS.forEach(t=>(t.quick||[]).forEach(q=>{QUICK[q.cmd]={label:q.label,confirm:!!q.confirm,tool:t.id};}));
const TOOL_LABEL=Object.fromEntries(TOOLS.map(t=>[t.id,t.title]));


N.tools={APPS,SITES,APP_RE,TOOLS,QUICK,TOOL_LABEL};
})(window.AykoNotch);
