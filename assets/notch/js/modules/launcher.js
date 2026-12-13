/* Percorso: assets/notch/js/modules/launcher.js
 * Launcher rapido: ricerca fuzzy multi-criterio (nome, parole, traslitterazione lato Python) e recenti.
 * La hotkey globale Alt+Shift+Space arriva da Qt (hotkeyPressed); Alt+Spazio funziona dentro la pagina. */
(function(N){'use strict';
const L=N.launcher={items:[],sel:0,rid:0};
const {el,icon}=N;
let input,list,empty,hint,recentBox,page,debounce=0;
const MOCK=['Chrome','Firefox','Visual Studio Code','Spotify','Discord','Notepad','Terminale','Esplora file','Impostazioni','Calcolatrice','Paint','Task Manager']
  .map((n,i)=>({id:'mock:'+i,name:n,kind:'app',source:'demo',icon:null}));

function iconEl(item){
  if(item.icon) return el('span',{class:'lico'},el('img',{src:item.icon,alt:''}));
  return el('span',{class:'lico fallback'},icon(item.kind==='uwp'?'grid':item.kind==='path'?'code':'app'));
}
function render(){
  if(!list) return;
  const items=L.items;
  list.replaceChildren(...items.map((item,i)=>{
    const row=el('button',{type:'button',class:'lrow'+(i===L.sel?' sel':''),'data-id':item.id,role:'option','aria-selected':String(i===L.sel)},
      iconEl(item),el('b',{text:item.name}),el('small',{text:item.source||item.kind||''}),el('span',{class:'lgo'},icon('right')));
    row.addEventListener('click',()=>L.launch(item.id));
    row.addEventListener('pointerenter',()=>{L.sel=i;render();});
    return row;
  }));
  empty.hidden=!!items.length;
  N.ui.fit();
}
function query(){
  const q=input.value;
  L.rid++;
  if(N.bridge&&N.bridge.launcherQuery){
    N.bridge.launcherQuery(q,String(L.rid));
    return;
  }
  const f=q.toLowerCase();
  L.items=MOCK.filter(a=>!f||a.name.toLowerCase().includes(f)).slice(0,8);
  L.sel=0;render();
}
L.results=function(p){
  if(!p||String(p.requestId)!==String(L.rid)) return;
  L.items=p.results||[];L.sel=0;render();
  if(!p.query&&p.results&&p.results.length) recentBox.hidden=false;
};
L.launch=function(id){
  if(N.bridge&&N.bridge.launcherLaunch) N.call('launcherLaunch',id);
  else N.pill.showToast('Apro '+((L.items.find(i=>i.id===id)||{}).name||'app'),{ttl:2200});
  N.ui.collapse();
};
L.toggle=function(){
  if(N.ui.level()==='panel'&&N.panel.tab==='launcher'){N.ui.collapse();return;}
  N.ui.expand();N.panel.setTab('launcher');
  setTimeout(()=>{input.focus();input.select();},40);
};
L.open=function(){L.toggle();};

N.modules.launcher={init(){
  page=document.querySelector('.page[data-page="launcher"]');
  input=el('input',{id:'lsearch',class:'lsearch',type:'text',placeholder:'Cerca app, file, comandi…',autocomplete:'off',spellcheck:'false','aria-label':'Cerca'});
  list=el('div',{class:'llist',role:'listbox','aria-label':'Risultati'});
  empty=el('div',{class:'lempty'},icon('search'),el('b',{text:'Nessun risultato'}),el('span',{text:'Prova con meno lettere o un altro nome.'}));
  hint=el('div',{class:'lhint'},el('kbd',{text:'↑↓'}),' naviga · ',el('kbd',{text:'Invio'}),' apri · ',el('kbd',{text:'Esc'}),' chiudi');
  recentBox=el('div',{class:'lrec',hidden:true});
  page.append(el('div',{class:'lwrap'},el('div',{class:'lbar'},icon('search'),input,el('kbd',{text:'Alt+Shift+Spazio'})),list,empty,hint));
  input.addEventListener('input',()=>{clearTimeout(debounce);debounce=setTimeout(query,80);});
  input.addEventListener('keydown',e=>{
    if(e.key==='ArrowDown'){e.preventDefault();L.sel=(L.sel+1)%Math.max(1,L.items.length);render();}
    else if(e.key==='ArrowUp'){e.preventDefault();L.sel=(L.sel-1+Math.max(1,L.items.length))%Math.max(1,L.items.length);render();}
    else if(e.key==='Enter'){e.preventDefault();const it=L.items[L.sel];if(it) L.launch(it.id);}
    else if(e.key==='Escape'){e.stopPropagation();N.ui.collapse();}
  });
  N.bus.on('level',({level})=>{if(level==='panel'&&N.panel.tab==='launcher'){input.value='';query();}});
  N.bus.on('bootstrap',boot=>{
    if(boot.launcher&&boot.launcher.length){
      recentBox.hidden=false;
      recentBox.replaceChildren(el('span',{class:'muted',text:'Recenti'}),...boot.launcher.map(a=>{
        const b=el('button',{type:'button',class:'btn',text:a.name});b.addEventListener('click',()=>L.launch(a.id));return b;
      }));
      page.querySelector('.lwrap').append(recentBox);
    }
  });
}};
})(window.AykoNotch);
