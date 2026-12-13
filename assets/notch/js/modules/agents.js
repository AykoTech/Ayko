/* Percorso: assets/notch/js/modules/agents.js
 * Scheda Agenti AI + indicatori nella pillola/card. Legge N.state.agents e invia azioni a N.providers.agents:
 *   provider = { command(id, 'approve'|'deny'|'stop'|'restart') }
 * Il provider emette anche  N.bus 'agents:event' {type:'waiting'|'done'|'error', agent}  per card e toast. */
(function(N){'use strict';
const G=N.agents={};
const {el}=N;
const LABEL={idle:'Inattivo',thinking:'Ragiona',running:'In esecuzione',waiting:'Approvazione',done:'Completato',error:'Errore'};
let list,sigs=new Map();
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
  if(a.status==='waiting') return[mk('Approva','approve','primary'),mk('Nega','deny')];
  if(a.status==='thinking'||a.status==='running') return[mk('Interrompi','stop')];
  if(a.status==='done'||a.status==='error') return[mk('Riavvia (demo)','restart')];
  return[];
}
function build(a){
  const row=el('div',{class:'agent','data-status':a.status,'data-id':a.id},
    ringEl(a),
    el('div',{},el('b',{text:a.name}),el('small',{text:a.status==='waiting'&&a.approval?a.approval.prompt:(a.task||LABEL[a.status])})),
    el('span',{class:'chipst',text:LABEL[a.status]||a.status}),
    el('div',{class:'abar'},el('i')),
    el('div',{class:'aact'},actions(a)));
  row.querySelector('.abar').hidden=a.status==='idle';
  row.querySelector('.abar i').style.setProperty('--f',Math.round((a.progress||0)*100)+'%');
  return row;
}
function render(agents){
  const live=new Set();
  for(const a of agents){
    live.add(a.id);
    const sig=[a.status,a.task,a.approval&&a.approval.prompt].join('|');
    let row=list.querySelector('[data-id="'+a.id+'"]');
    if(!row||sigs.get(a.id)!==sig){            // cambio strutturale: ricostruisce la riga
      const nr=build(a);row?row.replaceWith(nr):list.append(nr);sigs.set(a.id,sig);
    }else{                                      // solo avanzamento: aggiorna la barra
      row.querySelector('.abar i').style.setProperty('--f',Math.round((a.progress||0)*100)+'%');
    }
  }
  [...list.children].forEach(r=>{if(!live.has(r.dataset.id)) r.remove();});
  const active=agents.filter(a=>['thinking','running','waiting'].includes(a.status)).length;
  N.panel.setBadge('agents',active||'');
  N.panel.setPip('agents',agents.some(a=>a.status==='waiting'));
}

N.modules.agents={init(){
  list=el('div',{class:'agents'});
  document.querySelector('.page[data-page="agents"]').append(list);
  N.bus.on('state:agents',render);

  /* eventi dal provider -> card / toast quando il pannello è chiuso */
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
