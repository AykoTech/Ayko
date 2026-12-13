/* Percorso: assets/notch/js/modules/system.js
 * Scheda Sistema: CPU, RAM, rete, batteria con sparkline. Legge N.state.system; il provider
 * (N.providers.system) espone start()/stop() e viene avviato solo quando la scheda è visibile. */
(function(N){'use strict';
const Y=N.sysview={};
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
function paint(s){
  if(!s||!tiles.cpu) return;
  tiles.cpu.val.replaceChildren(Math.round(s.cpu.v)+'',el('small',{text:'%'}));tiles.cpu.root.dataset.warn=s.cpu.v>85?'1':'0';draw('cpu',s.cpu.h,100);
  tiles.ram.val.replaceChildren(Math.round(s.ram.v)+'',el('small',{text:'%'}));tiles.ram.root.dataset.warn=s.ram.v>85?'1':'0';draw('ram',s.ram.h,100);
  const mx=Math.max(50,...s.net.h);
  tiles.net.val.replaceChildren(Math.round(s.net.down)+'',el('small',{text:'KB/s ↓  '+Math.round(s.net.up)+' ↑'}));draw('net',s.net.h,mx);
  tiles.bat.val.replaceChildren(Math.round(s.bat.v)+'',el('small',{text:'%'+(s.bat.charging?' ⚡':'')}));
  tiles.bat.root.dataset.warn=(s.bat.v<20&&!s.bat.charging)?'1':'0';draw('bat',s.bat.h,100);
}
function sync(){
  const p=N.providers.system;if(!p) return;
  const want=N.ui.level()==='panel'&&N.panel.tab==='system';
  if(want&&!running){running=true;p.start();}
  else if(!want&&running){running=false;p.stop();}
}
N.modules.system={init(){
  const page=document.querySelector('.page[data-page="system"]');
  page.append(el('div',{class:'sysgrid'},tile('cpu','CPU','sys'),tile('ram','Memoria','sys'),tile('net','Rete','wifi'),tile('bat','Batteria','battery')));
  N.bus.on('state:system',paint);N.bus.on('tab',sync);N.bus.on('level',sync);
  if(N.state.system) paint(N.state.system);
}};
})(window.AykoNotch);
