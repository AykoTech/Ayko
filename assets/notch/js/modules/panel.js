/* Percorso: assets/notch/js/modules/panel.js
 * Schede del pannello: Home | Media | Shelf | Agenti | Stats | Calendario | Inbox | Impostazioni (+ Demo).
 * "launcher" è una scheda nascosta usata dalla vista launcher. */
(function(N){'use strict';
const P=N.panel={tab:'home',tabs:[]};
const {el,icon}=N;
let nav,view;

P.tabs=[
  {id:'home',label:'Home',icon:'home'},
  {id:'media',label:'Media',icon:'music'},
  {id:'shelf',label:'Shelf',icon:'tray'},
  {id:'agents',label:'Agenti',icon:'bot'},
  {id:'system',label:'Stats',icon:'pulse'},
  {id:'calendar',label:'Agenda',icon:'calendar'},
  {id:'inbox',label:'Inbox',icon:'inbox'},
  {id:'settings',label:'Setup',icon:'settings'},
  {id:'launcher',label:'Launcher',icon:'search',hidden:true}
];
if(N.config.dev) P.tabs.push({id:'demo',label:'Demo',icon:'flask'});

P.setTab=function(id){
  if(!P.tabs.some(t=>t.id===id)) return;
  const prev=P.tab;P.tab=id;view.dataset.tab=id;
  nav.querySelectorAll('.tab').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.tab===id)));
  document.querySelectorAll('.page').forEach(p=>p.classList.toggle('active',p.dataset.page===id));
  if(prev!==id) N.bus.emit('tab',{tab:id,prev});
  N.ui.fit();
};
P.setBadge=(id,text)=>{const b=nav.querySelector('.tab[data-tab="'+id+'"] .badge');if(b) b.textContent=text?String(text):'';};
P.setPip=(id,on)=>{const p=nav.querySelector('.tab[data-tab="'+id+'"] .pip');if(p) p.hidden=!on;};

N.modules.panel={init(){
  nav=N.$('tabs');view=N.$('view');
  nav.replaceChildren(...P.tabs.filter(t=>!t.hidden).map(t=>{
    const b=el('button',{type:'button',role:'tab',class:'tab','data-tab':t.id,'aria-selected':'false','aria-label':t.label,title:t.label},
      icon(t.icon),el('span',{text:t.label}),el('span',{class:'badge'}),el('span',{class:'pip',hidden:true}));
    b.addEventListener('click',()=>P.setTab(t.id));return b;
  }));
  document.querySelectorAll('.page').forEach(p=>{if(!P.tabs.some(t=>t.id===p.dataset.page)) p.remove();});
  P.setTab('home');
}};
})(window.AykoNotch);
