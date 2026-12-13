/* Percorso: assets/notch/js/modules/shelf.js
 * File Shelf: drag-and-drop reale (Qt intercetta i file di Explorer), persistenza su disco,
 * anteprime, apri/rivela/copia e drag-out verso altre app Windows. */
(function(N){'use strict';
const S=N.shelf={MAX:24};
const {el,icon,fmtSize}=N;
let dz,grid,count,btnClear,btnOpen,btnReveal,depth=0,prevLevel='pill',seq=0;

const EXT={image:/\.(png|jpe?g|gif|webp|svg|bmp)$/i,archive:/\.(zip|rar|7z|tar|gz)$/i,code:/\.(js|ts|py|html|css|json|java|c|cpp|rs|go|sh|sql)$/i};
function kindOf(name,type){
  if((type||'').startsWith('image/')||EXT.image.test(name)) return'image';
  if(EXT.archive.test(name)) return'archive';
  if(EXT.code.test(name)) return'code';
  return'file';
}
const items=()=>N.state.shelf.items;
const setItems=arr=>N.setState('shelf',{items:arr});
const backend=()=>!!(N.bridge&&N.bridge.shelfAction);

S.apply=function(list){
  const normalized=(list||[]).map(it=>({
    id:it.id,name:it.name||String(it.path||'').split(/[\\/]/).pop(),size:it.size||0,kind:it.kind||kindOf(it.name||''),
    path:it.path||'',thumb:it.thumb||null,backend:true
  }));
  setItems(normalized);
  render();
};

S.add=function(files,{mock=false,silent=false}={}){
  const added=[];
  for(const f of files){
    if(items().length+added.length>=S.MAX) break;
    const kind=kindOf(f.name,f.type);let thumb=null;
    if(kind==='image'&&!mock&&typeof URL!=='undefined'&&URL.createObjectURL&&typeof Blob!=='undefined'&&f instanceof Blob){
      try{thumb=URL.createObjectURL(f);}catch(e){thumb=null;}
    }
    added.push({id:'f'+(++seq),name:f.name,size:f.size||0,type:f.type||'',kind,thumb,mock});
  }
  if(!added.length) return 0;
  setItems(items().concat(added));render();
  if(!silent) N.pill.showToast(added.length+' file nello shelf',{ttl:2600});
  return added.length;
};
S.remove=function(id){
  const it=items().find(i=>i.id===id);
  if(it&&it.backend) N.call('shelfAction',id,'remove');
  else{
    if(it&&it.thumb&&URL.revokeObjectURL) URL.revokeObjectURL(it.thumb);
    setItems(items().filter(i=>i.id!==id));render();
  }
};
S.clear=function(){
  if(backend()&&items().some(i=>i.backend)){
    items().filter(i=>i.backend).forEach(i=>N.call('shelfAction',i.id,'remove'));
    setItems(items().filter(i=>!i.backend));render();
  }else{
    items().forEach(i=>{if(i.thumb&&URL.revokeObjectURL) URL.revokeObjectURL(i.thumb);});
    setItems([]);render();
  }
};
S.addMock=function(n=2,opts={}){
  const pool=[['Report-Q4.pdf',1843200,'application/pdf'],['screenshot.png',523000,'image/png'],['progetto.zip',9437184,'application/zip'],
    ['note.txt',3200,'text/plain'],['main.py',8800,'text/x-python'],['design.jpg',1288000,'image/jpeg']];
  const files=[];for(let i=0;i<n;i++){const p=pool[(seq+i)%pool.length];files.push({name:p[0],size:p[1],type:p[2]});}
  return S.add(files,{mock:true,silent:!!opts.silent});
};

/* ---- trascinamento: stato dell'isola ---- */
S.setDragging=function(on){
  if(N.state.shelf.dragging===on) return;
  N.setState('shelf',{dragging:on});
  const lv=N.ui.level();
  if(on){
    if(lv==='panel') N.panel.setTab('shelf');
    else{prevLevel=lv==='drop'?prevLevel:lv;N.ui.setLevel('drop');}
  }else if(lv==='drop') N.ui.setLevel(prevLevel==='panel'?'panel':'pill');
};
const hasFiles=e=>{const t=e.dataTransfer&&e.dataTransfer.types;return!!t&&Array.prototype.indexOf.call(t,'Files')>=0;};

function tile(it){
  const th=el('div',{class:'th'},it.thumb?el('img',{src:it.thumb,alt:''}):icon(it.kind==='image'?'image':it.kind==='archive'?'archive':it.kind==='code'?'code':'file'));
  const rm=el('button',{type:'button',class:'rm','aria-label':'Rimuovi '+it.name,title:'Rimuovi'},icon('x'));
  rm.addEventListener('click',e=>{e.stopPropagation();S.remove(it.id);});
  const t=el('div',{class:'tile','data-id':it.id,title:it.name+' · '+fmtSize(it.size),tabindex:'0'},rm,th,
    el('div',{class:'nm',text:it.name}),el('div',{class:'sz',text:fmtSize(it.size)}),
    el('div',{class:'tact'},
      (()=>{const b=el('button',{type:'button',class:'ib','aria-label':'Apri',title:'Apri'},icon('eye'));b.addEventListener('click',e=>{e.stopPropagation();it.backend?N.call('shelfAction',it.id,'open'):N.pill.showToast('Apri '+it.name,{ttl:1600});});return b;})(),
      (()=>{const b=el('button',{type:'button',class:'ib','aria-label':'Rivela nel file manager',title:'Rivela'},icon('folder'));b.disabled=!it.backend;b.addEventListener('click',e=>{e.stopPropagation();N.call('shelfAction',it.id,'reveal');});return b;})(),
      (()=>{const b=el('button',{type:'button',class:'ib','aria-label':'Trascina fuori',title:'Trascina in un\'altra app'},icon('drag'));b.disabled=!it.backend;b.addEventListener('pointerdown',e=>{e.stopPropagation();N.call('shelfAction',it.id,'drag');});return b;})()));
  t.addEventListener('click',()=>{if(it.backend) N.call('shelfAction',it.id,'open');});
  t.addEventListener('keydown',e=>{if(e.key==='Enter'&&it.backend) N.call('shelfAction',it.id,'open');});
  return t;
}
function render(){
  if(!grid) return;
  const st=N.state.shelf,its=st.items;
  dz.classList.toggle('over',!!st.dragging);
  count.textContent=its.length?its.length+' file':'Vuoto';
  btnClear.disabled=!its.length;
  btnOpen.disabled=!its.length;
  grid.replaceChildren(...its.map(tile));
  N.panel.setBadge('shelf',its.length||'');
  N.ui.fit();
}

N.modules.shelf={init(){
  const page=document.querySelector('.page[data-page="shelf"]');
  dz=el('div',{class:'dz'},icon('tray'),el('b',{text:'Trascina qui i file'}),el('small',{text:'Restano nello shelf anche dopo il riavvio'}));
  grid=el('div',{class:'shelf'});count=el('small');
  btnClear=el('button',{type:'button',class:'btn',text:'Svuota'});
  btnOpen=el('button',{type:'button',class:'btn',text:'Apri cartella'});
  btnReveal=el('button',{type:'button',class:'btn',text:'Apri primo'});
  btnClear.addEventListener('click',()=>N.guarded(btnClear,true,S.clear));
  btnOpen.addEventListener('click',()=>{const it=items()[0];if(it&&it.backend) N.call('shelfAction',it.id,'reveal');});
  btnReveal.addEventListener('click',()=>{const it=items()[0];if(it&&it.backend) N.call('shelfAction',it.id,'open');});
  page.append(dz,grid,el('div',{class:'sfoot'},count,el('span',{class:'sp'}),btnReveal,btnOpen,btnClear));

  const dropLabel=N.$('drop');
  if(dropLabel) dropLabel.append(el('div',{class:'dropzone'},icon('tray'),el('b',{text:'Rilascia per parcheggiare'}),el('span',{text:'File Shelf'})));

  document.addEventListener('dragenter',e=>{if(!hasFiles(e)) return;e.preventDefault();if(depth++===0) S.setDragging(true);});
  document.addEventListener('dragover',e=>{if(!hasFiles(e)) return;e.preventDefault();if(e.dataTransfer) e.dataTransfer.dropEffect='copy';});
  document.addEventListener('dragleave',e=>{if(!hasFiles(e)) return;depth=Math.max(0,depth-1);if(depth===0) S.setDragging(false);});
  document.addEventListener('drop',e=>{
    if(!hasFiles(e)) return;e.preventDefault();depth=0;
    const files=Array.prototype.slice.call(e.dataTransfer.files||[]);
    S.setDragging(false);S.add(files);
  });
  N.bus.on('state:shelf',render);render();
}};
})(window.AykoNotch);
