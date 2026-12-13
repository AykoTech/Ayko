/* Percorso: assets/notch/js/modules/system.js
 * Scheda Stats: CPU, GPU, RAM, temperatura, rete e disco con sparkline. Il provider
 * (N.providers.system) espone start()/stop() e viene avviato solo quando la scheda è visibile. */
(function(N){'use strict';
const {el,icon}=N;
const NS='http://www.w3.org/2000/svg';
const W=120,H=30;
let tiles={},running=false;

function spark(){
  const s=document.createElementNS(NS,'svg');s.setAttribute('viewBox','0 0 '+W+' '+H);s.setAttribute('preserveAspectRatio','none');
  const pg=document.createElementNS(NS,'polygon'),pl=document.createElementNS(NS,'polyline');s.append(pg,pl);return{svg:s,pg,pl};
}
function tile(key,label,ic){
  const sp=spark(),val=el('div',{class:'sv'});
  const root=el('div',{class:'stat','data-key':key},el('div',{class:'sh'},icon(ic),label),val,sp.svg);
  tiles[key]={root,val,sp};return root;
}
function draw(key,hist,max){
  const t=tiles[key];if(!t||!hist||hist.length<2) return;
  const top=max||100,n=hist.length;
  const pts=hist.map((v,i)=>((i/(n-1))*W).toFixed(1)+','+(H-1-Math.min(1,v/top)*(H-3)).toFixed(1)).join(' ');
  t.sp.pl.setAttribute('points',pts);t.sp.pg.setAttribute('points','0,'+H+' '+pts+' '+W+','+H);
}
const h=arr=>Array.isArray(arr)?arr:[];
function paint(raw){
  if(!raw||!tiles.cpu) return;
  const s=N.normSystem(raw)||raw;
  const cpu=s.cpu||{v:0,h:[]},ram=s.ram||{v:0,h:[]},gpu=s.gpu||{v:0,h:[]},temp=s.temp||{v:0,h:[]},net=s.net||{down:0,up:0,h:[]},disk=s.disk||{v:0,h:[]};
  tiles.cpu.val.replaceChildren(Math.round(cpu.v)+'',el('small',{text:'%'}));tiles.cpu.root.dataset.warn=cpu.v>85?'1':'0';draw('cpu',h(cpu.h),100);
  const gv=raw.gpu&&raw.gpu.value==null?null:gpu.v;
  tiles.gpu.val.replaceChildren(gv==null?'n/d':Math.round(gv)+'',el('small',{text:gv==null?'':'%'}));tiles.gpu.root.dataset.warn=gv>90?'1':'0';draw('gpu',h(gpu.h),100);
  tiles.ram.val.replaceChildren(Math.round(ram.v)+'',el('small',{text:'%'}));tiles.ram.root.dataset.warn=ram.v>85?'1':'0';draw('ram',h(ram.h),100);
  tiles.temp.val.replaceChildren(temp.v?Math.round(temp.v):'—',el('small',{text:'°C'}));tiles.temp.root.dataset.warn=temp.v>85?'1':'0';draw('temp',h(temp.h),100);
  const mx=Math.max(50,...h(net.h));
  tiles.net.val.replaceChildren(Math.round(net.down)+'',el('small',{text:'KB/s ↓  '+Math.round(net.up)+' ↑'}));draw('net',h(net.h),mx);
  tiles.disk.val.replaceChildren(Math.round(disk.v)+'',el('small',{text:'% · '+Math.round(disk.free||0)+' GB liberi'}));tiles.disk.root.dataset.warn=disk.v>90?'1':'0';draw('disk',h(disk.h),100);
}
function sync(){
  const p=N.providers.system;if(!p) return;
  const want=N.ui.level()==='panel'&&N.panel.tab==='system';
  if(want&&!running){running=true;p.start();}
  else if(!want&&running){running=false;p.stop();}
}
N.modules.system={init(){
  const page=document.querySelector('.page[data-page="system"]');
  page.append(el('div',{class:'sysgrid'},
    tile('cpu','CPU','sys'),tile('gpu','GPU','gauge'),tile('ram','Memoria','sys'),
    tile('temp','Temp','temp'),tile('net','Rete','wifi'),tile('disk','Disco','disk')));
  N.bus.on('state:system',paint);N.bus.on('tab',sync);N.bus.on('level',sync);
  if(N.state.system) paint(N.state.system);
}};
})(window.AykoNotch);
