/* Percorso: assets/notch/js/modules/demo.js
 * Scheda Demo (solo con config.dev): pulsanti per provare subito ogni stato, card, HUD, trascinamento,
 * agenti e media con i dati simulati. Non contiene logica: chiama le stesse API dei moduli reali. */
(function(N){'use strict';
const {el}=N;
const sec=(title,btns)=>el('div',{},el('h4',{text:title}),el('div',{class:'quick'},btns.map(([label,fn])=>{
  const b=el('button',{type:'button',class:'btn',text:label,'data-demo':label});b.addEventListener('click',fn);return b;})));
const sys=p=>N.setState('sys',p);

N.modules.demo={init(){
  const page=document.querySelector('.page[data-page="demo"]');
  if(!page||!N.config.dev) return;
  const A=N.assistant,ag=()=>N.providers.agents,md=()=>N.providers.media;
  let longN=0;
  page.append(el('div',{class:'demo'},
    sec('Pillola',[
      ['Riposo',()=>{N.pill.clearToast();N.pill.setBusy(false);A.setState('idle');sys({listening:false,speaking:false});}],
      ['In ascolto',()=>sys({listening:true,speaking:false})],
      ['Parla',()=>sys({speaking:true})],
      ['Elaborazione',()=>{N.pill.setBusy(true);A.setState('processing');setTimeout(()=>{N.pill.setBusy(false);A.setState('idle');},2600);}],
      ['Toast ok',()=>{A.setState('ok');N.pill.showToast('Opened chrome',{ttl:3000});}],
      ['Toast errore',()=>{A.setState('error');N.pill.showToast('Tool non trovato',{tone:'error',ttl:3000});}],
      ['Focus on/off',()=>sys({focus:!N.state.sys.focus})]]),
    sec('Card',[
      ['Risposta lunga',()=>N.cards.show({kind:'result',title:'Gmail e Calendario',body:'3 non lette; ultime 3:\n1) Mario, 09:12, Riunione\n2) Lara, 08:40, Fattura\n3) Team, ieri, Release',ttl:N.cards.TTL.result,
        actions:[{label:'Leggi tutto',onClick:N.ui.expand},{label:'Dashboard',onClick:()=>N.call('requestWindow','show_dashboard')}]})],
      ['Errore',()=>N.cards.show({kind:'error',title:'Errore',body:'Impossibile aprire "xyz": app non trovata',ttl:N.cards.TTL.error,actions:[{label:'Dettagli',onClick:N.ui.expand}]})],
      ['Conferma',()=>N.cards.show({kind:'confirm',title:'Conferma',body:"Vuoi chiudere chrome? Di' sì o no.",ttl:N.cards.TTL.confirm,
        actions:[{label:'Sì',primary:true,onClick:()=>N.cards.hide()},{label:'No',onClick:()=>N.cards.hide()}]})],
      ['Avviso info',()=>A.onNotice({title:'LLM di nuovo disponibile',level:'info',ttl_s:6})],
      ['Avviso warn',()=>A.onNotice({title:'Batteria in esaurimento',body:'18% rimasto.',level:'warn',ttl_s:10,actions:[{label:'Stato',command:'battery status'}]})],
      ['Avviso urgente',()=>A.onNotice({title:'Batteria quasi scarica',body:'7% rimasto: collega il caricabatterie.',level:'urgent',ttl_s:15})]]),
    sec('HUD',[
      ['Volume +',()=>N.hud.step('volume',15)],['Volume −',()=>N.hud.step('volume',-15)],['Muto',()=>N.hud.show('volume',0)],
      ['Luminosità +',()=>N.hud.step('brightness',15)],['Luminosità −',()=>N.hud.step('brightness',-15)]]),
    sec('Shelf / trascinamento',[
      ['Simula trascinamento',()=>{N.ui.collapse();setTimeout(()=>N.shelf.setDragging(true),60);}],
      ['Annulla trascinamento',()=>N.shelf.setDragging(false)],
      ['Rilascia 2 file',()=>{N.shelf.setDragging(false);N.shelf.addMock(2);}],
      ['Svuota shelf',()=>N.shelf.clear()]]),
    sec('Agenti AI',[
      ['Scenario completo',()=>ag()&&ag().scenario('full','claude')],
      ['Richiedi approvazione',()=>ag()&&ag().scenario('approval')],
      ['Errore',()=>ag()&&ag().scenario('error')],
      ['Reset',()=>ag()&&ag().scenario('reset')]]),
    sec('Media',[
      ['Play / Pausa',()=>md()&&md().command('toggle')],
      ['Successivo',()=>md()&&md().command('next')],
      ['Brano 1',()=>md()&&md().command('select',0)],['Brano 2',()=>md()&&md().command('select',1)],['Brano 3',()=>md()&&md().command('select',2)]]),
    sec('Livelli',[
      ['Pillola',()=>N.ui.setLevel('pill')],['Card',()=>N.cards.show({kind:'notice',tone:'info',title:'Livello card',body:'Demo '+(++longN),ttl:4000,actions:[]})],
      ['Drop',()=>N.ui.setLevel('drop')]])
  ));
}};
})(window.AykoNotch);
