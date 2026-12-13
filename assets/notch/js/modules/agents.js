/* Percorso: assets/notch/js/modules/agents.js
 * Scheda Agenti AI + indicatori nella pillola/card. Legge N.state.agents e invia azioni a
 * N.providers.agents: command(id, 'focus'|'approve'|'deny'|'stop'|'dismiss').
 * Il backend manda i banner di attesa/fine turno; il mock usa N.bus 'agents:event'. */
(function(N){'use strict';
const G=N.agents={};
const {el,icon}=N;
const LABEL={idle:'Inattivo',thinking:'Ragiona',running:'In esecuzione',waiting:'Approvazione',done:'Completato',error:'Errore'};
let list,sigs=new Map(),head;
const cmd=(id,a)=>{const p=N.providers.agents;if(p) p.command(id,a);};

function ringEl(a){
  const COL={thinking:'167,139,250',running:'52,224,161',waiting:'255,176,32',done:'52,224,161',error:'255,92,122'};
  const r=el('span',{class:'ring'});
  r.style.setProperty('--rc','rgb('+(COL[a.status]||'120,140,170')+')');
  r.style.setProperty('--p',String(a.status==='idle'?0:(a.status==='waiting'?1:(a.progress||.2))));
  if(a.status==='thinking'||a.status==='running') r.dataset.spin='1';
  if(a.status==='waiting') r.dataset.pulse='1';
  return r;
}
function actions(a){
  const mk=(label,act,cls)=>{const b=el('button',{type:'button',class:'btn '+(cls||''),text:label});b.addEventListener('click',()=>cmd(a.id,act));return b;};
  const out=[];
  if(a.status==='waiting'){out.push(mk('Apri terminale','focus','primary'),mk('Nega','deny'),mk('Ignora','dismiss'));}
  else if(a.status==='running'||a.status==='thinking'){out.push(mk('Apri','focus'),mk('Interrompi','stop'));}
  else if(a.status==='error'||a.status==='done'){out.push(mk('Apri','focus'));}
  return out;
}
function build(a){
  const sub=a.status==='waiting'&&a.approval?a.approval.prompt:(a.task||(a.cwd||''));
  const row=el('div',{class:'agent','data-status':a.status,'data-id':a.id},
    ringEl(a),
    el('div',{class:'amain'},el('b',{},a.name,a.assistant?el('span',{class:'atag',text:'Ayko'}):null),el('small',{text:sub})),
    el('span',{class:'chipst',text:LABEL[a.status]||a.status}),
    el('div',{class:'abar'},el('i')),
    el('div',{class:'aact'},actions(a)));
  row.querySelector('.abar').hidden=a.status==='idle';
  row.querySelector('.abar i').style.setProperty('--f',Math.round((a.progress||0)*100)+'%');
  return row;
}
function render(agents){
  if(!list) return;
  const live=new Set();
  for(const a of agents||[]){
    live.add(a.id);
    const sig=[a.status,a.task,a.approval&&a.approval.prompt,a.name].join('|');
    let row=list.querySelector('[data-id="'+CSS.escape(a.id)+'"]');
    if(!row||sigs.get(a.id)!==sig){
      const nr=build(a);row?row.replaceWith(nr):list.append(nr);sigs.set(a.id,sig);
    }else{
      row.querySelector('.abar i').style.setProperty('--f',Math.round((a.progress||0)*100)+'%');
    }
  }
  [...list.children].forEach(r=>{if(!live.has(r.dataset.id)) r.remove();});
  const active=(agents||[]).filter(a=>['thinking','running','waiting'].includes(a.status)).length;
  const waiting=(agents||[]).filter(a=>a.status==='waiting').length;
  if(head) head.textContent=agents&&agents.length?(agents.length+' sessioni · '+active+' attive'+(waiting?' · '+waiting+' in attesa':'')):'Nessuna sessione attiva';
  N.panel.setBadge('agents',active||'');
  N.panel.setPip('agents',waiting>0);
  N.ui.fit();
}

N.modules.agents={init(){
  const page=document.querySelector('.page[data-page="agents"]');
  head=el('div',{class:'ahead'},el('span',{class:'muted'}));
  const hooks=el('button',{type:'button',class:'btn',text:'Hook'});
  hooks.addEventListener('click',()=>N.panel.setTab('settings'));
  page.append(el('div',{class:'abarhead'},head,hooks),el('div',{class:'agents',id:'agentList'}));
  list=N.$('agentList');
  N.bus.on('state:agents',render);

  /* eventi dal provider mock -> card / toast quando il pannello è chiuso */
  N.bus.on('agents:event',({type,agent})=>{
    if(!agent) return;
    if(type==='waiting'&&N.ui.level()!=='panel'){
      N.cards.show({kind:'agent',tone:'warn',title:agent.name+' chiede approvazione',body:agent.approval?agent.approval.prompt:'',ttl:N.cards.TTL.confirm,
        actions:[{label:'Approva',primary:true,onClick:()=>{cmd(agent.id,'approve');N.cards.hide();}},
                 {label:'Nega',onClick:()=>{cmd(agent.id,'deny');N.cards.hide();}},
                 {label:'Apri',onClick:()=>{N.ui.expand();N.panel.setTab('agents');}}]});
    }else if(type==='done'){
      N.pill.showToast(agent.name+' · completato',{ttl:3500});
    }else if(type==='error'&&N.ui.level()!=='panel'){
      N.cards.show({kind:'error',title:agent.name+': errore',body:agent.task||'Operazione fallita',ttl:N.cards.TTL.error,
        actions:[{label:'Dettagli',onClick:()=>{N.ui.expand();N.panel.setTab('agents');}}]});
    }
  });
  if(N.state.agents.length) render(N.state.agents);
}};
})(window.AykoNotch);
