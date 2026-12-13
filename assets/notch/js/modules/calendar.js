/* Percorso: assets/notch/js/modules/calendar.js
 * Vista mensile (lun-dom) + promemoria. I dati arrivano dal backend (ICS + SQLite); senza bridge
 * resta una griglia vuota con i promemoria locali della sessione. */
(function(N){'use strict';
const C=N.calendar={data:null,selected:null};
const {el,icon}=N;
let title,grid,side,remList,form,addInput,addDue,refreshBtn;
const WD=['Lun','Mar','Mer','Gio','Ven','Sab','Dom'];
const MONTHS=['gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre'];

function monthTitle(d){return (d&&d.title)||(d?MONTHS[(d.month||1)-1]+' '+d.year:'');}
function eventsOf(day){return (day&&day.events)||[];}

function nav(delta){
  const d=C.data||{year:new Date().getFullYear(),month:new Date().getMonth()+1};
  let m=d.month+delta,y=d.year;
  if(m<1){m=12;y--;}if(m>12){m=1;y++;}
  C.load(y,m);
}
C.load=function(y,m){
  if(N.bridge&&N.bridge.calendarMonth){
    N.bridge.calendarMonth(y,m,p=>{try{C.apply(JSON.parse(p));}catch(e){}});
  }
};
function dayCell(day){
  const ev=eventsOf(day);
  const c=el('button',{type:'button',class:'cday'+(day.inMonth?'':' out')+(day.today?' today':'')+(C.selected===day.date?' sel':''),'data-date':day.date},
    el('span',{class:'cnum',text:String(day.day)}),
    el('span',{class:'cevs'},ev.slice(0,2).map(e=>el('i',{class:'cev'+(e.kind==='reminder'?' rem':''),text:e.title,title:e.title})),
      ev.length>2?el('i',{class:'cev more',text:'+'+(ev.length-2)}):null));
  c.addEventListener('click',()=>{C.selected=day.date;renderSide();grid.querySelectorAll('.cday').forEach(x=>x.classList.toggle('sel',x.dataset.date===day.date));});
  c.addEventListener('dblclick',()=>{C.selected=day.date;addInput.focus();});
  return c;
}
function selectedDay(){
  if(!C.data) return null;
  for(const week of C.data.weeks||[]) for(const day of week) if(day.date===C.selected) return day;
  return null;
}
function renderSide(){
  if(!side) return;
  const day=selectedDay();
  side.replaceChildren();
  if(!day){side.append(el('div',{class:'nempty'},icon('calendar'),el('b',{text:'Scegli un giorno'}),el('span',{text:'Clicca un giorno per vedere gli eventi.'})));return;}
  side.append(el('div',{class:'shead'},el('b',{text:new Date(day.date+'T12:00:00').toLocaleDateString('it-IT',{weekday:'long',day:'numeric',month:'long'})})));
  const ev=eventsOf(day);
  if(!ev.length) side.append(el('small',{class:'muted',text:'Nessun evento'}));
  ev.forEach(e=>side.append(el('div',{class:'sev'},el('i',{class:'sdot'+(e.kind==='reminder'?' rem':'')}),el('b',{text:e.title}),
    e.start&&!e.allDay?el('small',{text:String(e.start).slice(11,16)}):null)));
  const rem=(C.data.reminders||[]);
  if(rem.length){
    side.append(el('div',{class:'shead'},el('b',{text:'Promemoria'})));
    rem.forEach(r=>{
      const row=el('div',{class:'srem'+(r.done?' done':'')},
        el('button',{type:'button',class:'ck','aria-label':r.done?'Riapri':'Completa',title:r.done?'Riapri':'Completa'},icon(r.done?'check':'circle')),
        el('span',{text:r.title}),
        r.due?el('small',{text:new Date(r.due).toLocaleString('it-IT',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})}):null,
        (()=>{const b=el('button',{type:'button',class:'ib rm','aria-label':'Elimina',title:'Elimina'},icon('x'));b.addEventListener('click',()=>C.remove(r.id));return b;})());
      row.querySelector('.ck').addEventListener('click',()=>C.toggle(r.id));
      side.append(row);
    });
  }
}

C.render=function(){
  if(!C.data||!grid) return;
  title.textContent=monthTitle(C.data);
  grid.replaceChildren(...(C.data.weeks||[]).flatMap(week=>week.map(dayCell)));
  remList.replaceChildren(...(C.data.reminders||[]).map(r=>el('span',{class:'rchip'+(r.done?' done':''),title:r.title},r.title)));
  renderSide();
  N.ui.fit();
};
C.apply=function(data){
  if(!data) return;
  C.data=data;
  if(!C.selected||!data.weeks||!data.weeks.some(w=>w.some(d=>d.date===C.selected))) C.selected=data.weeks&&data.weeks[0]?data.weeks[0].find(d=>d.today)?.date||data.weeks[0][0].date:null;
  C.render();
};
C.add=function(){
  const titleText=N.clean(addInput.value);
  if(!titleText) {addInput.focus();return;}
  const due=addDue.value||'';
  if(N.bridge&&N.bridge.reminderAdd) N.bridge.reminderAdd(titleText,due,()=>{});
  else {
    C.data=C.data||{weeks:[],reminders:[]};
    C.data.reminders=C.data.reminders||[];C.data.reminders.push({id:'r'+Date.now(),title:titleText,due,done:false});C.render();
  }
  addInput.value='';addDue.value='';
};
C.toggle=function(id){
  if(N.bridge&&N.bridge.reminderToggle) N.bridge.reminderToggle(id,()=>{});
  else {const r=(C.data.reminders||[]).find(x=>x.id===id);if(r) r.done=!r.done;C.render();}
};
C.remove=function(id){
  if(N.bridge&&N.bridge.reminderDelete) N.bridge.reminderDelete(id,()=>{});
  else {C.data.reminders=(C.data.reminders||[]).filter(x=>x.id!==id);C.render();}
};

N.modules.calendar={init(){
  const page=document.querySelector('.page[data-page="calendar"]');
  title=el('b',{class:'ctitle'});
  grid=el('div',{class:'cgrid'},WD.map(d=>el('span',{class:'cwd',text:d})));
  side=el('div',{class:'cside'});
  remList=el('div',{class:'rchips'});
  addInput=el('input',{class:'fin',type:'text',placeholder:'Nuovo promemoria…',maxlength:'200','aria-label':'Titolo promemoria'});
  addDue=el('input',{class:'fin',type:'datetime-local','aria-label':'Scadenza'});
  form=el('form',{class:'rform'},
    el('div',{class:'rrow'},addInput,addDue,el('button',{type:'submit',class:'btn primary',text:'Aggiungi'})));
  form.addEventListener('submit',e=>{e.preventDefault();C.add();});
  refreshBtn=el('button',{type:'button',class:'ib','aria-label':'Aggiorna calendario',title:'Aggiorna ICS'},icon('refresh'));
  refreshBtn.addEventListener('click',()=>{if(N.bridge&&N.bridge.calendarRefresh) N.bridge.calendarRefresh(p=>{try{C.apply(JSON.parse(p));}catch(e){}});});
  const prev=el('button',{type:'button',class:'ib','aria-label':'Mese precedente'},icon('left'));
  const next=el('button',{type:'button',class:'ib','aria-label':'Mese successivo'},icon('right'));
  prev.addEventListener('click',()=>nav(-1));next.addEventListener('click',()=>nav(1));
  const today=el('button',{type:'button',class:'btn',text:'Oggi'});
  today.addEventListener('click',()=>{const d=new Date();C.load(d.getFullYear(),d.getMonth()+1);});
  page.append(
    el('div',{class:'chead'},prev,title,next,el('span',{class:'sp'}),refreshBtn,today),
    el('div',{class:'cmain'},el('div',{class:'cleft'},grid),side),
    el('div',{class:'cfoot'},form,remList));
  N.bus.on('state:calendar',()=>{});
  if(N.boot&&N.boot.calendar) C.apply(N.boot.calendar);
}};
})(window.AykoNotch);
