/* Percorso: assets/notch/js/modules/media.js
 * Scheda Media: copertina, titolo, progresso con seek, controlli, visualizzatore audio e testi sincronizzati.
 * Legge lo stato da N.state.media e invia i comandi a N.providers.media (mock oggi, reale poi):
 *   provider = { command(name,arg) /* toggle|play|pause|next|prev|seek(0..1) *\/, getLevels(n) -> number[0..1] } */
(function(N){'use strict';
const M=N.media={};
const {el,icon,fmtTime}=N;
let cover,title,artist,album,cur,dur,bar,fill,play,viz,lyr,raf=0,ctx=null,lastIdx=-2,bars=[];
const prov=()=>N.providers.media;
const cmd=(c,a)=>{const p=prov();if(p) p.command(c,a);};

function lyricIndex(m){
  const L=(m.track&&m.track.lyrics)||[];let i=-1;
  for(let k=0;k<L.length;k++){if(L[k][0]<=m.position) i=k; else break;}
  return i;
}
function paintLyrics(m,force){
  const i=lyricIndex(m);
  if(i===lastIdx&&!force) return;lastIdx=i;
  const L=(m.track&&m.track.lyrics)||[];
  lyr.replaceChildren(...[i-1,i,i+1].map((k,n)=>el('span',{class:n===1?'cur':'',text:L[k]?L[k][1]:'\u00a0'})));
}
function paint(m){
  if(!m||!m.track){paintEmpty();return;}
  const t=m.track;
  cover.style.setProperty('--h1',t.hue?t.hue[0]:198);cover.style.setProperty('--h2',t.hue?t.hue[1]:286);cover.dataset.playing=m.playing?'1':'0';
  cover.dataset.art=t.art?'1':'0';
  cover.style.backgroundImage=t.art?'url("'+t.art+'")':'';
  title.textContent=t.title;artist.textContent=t.artist;
  album.textContent=[t.album,m.source].filter(Boolean).join(' · ');
  cur.textContent=fmtTime(m.position);dur.textContent=fmtTime(m.duration);
  fill.style.setProperty('--f',(m.duration?m.position/m.duration*100:0).toFixed(2)+'%');
  if(play.dataset.p!==String(m.playing)){play.dataset.p=String(m.playing);play.replaceChildren(icon(m.playing?'pause':'play'));
    play.setAttribute('aria-label',m.playing?'Pausa':'Riproduci');}
  paintLyrics(m,false);
  loopMaybe();
}
function paintEmpty(){
  if(!title) return;
  title.textContent='Nessun media';artist.textContent='Apri un player (Spotify, YouTube Music, VLC…)';
  album.textContent='';cur.textContent='0:00';dur.textContent='0:00';fill.style.setProperty('--f','0%');
  cover.style.backgroundImage='';cover.dataset.playing='0';cover.dataset.art='0';
  lyr.replaceChildren(el('span',{class:'cur',text:'Il testo sincronizzato appare qui'}));
}

/* ---- visualizzatore: canvas a barre, attivo solo se la scheda è visibile ---- */
function visible(){return N.ui.level()==='panel'&&N.panel.tab==='media';}
function loopMaybe(){if(!raf&&visible()&&ctx) raf=requestAnimationFrame(draw);}
function draw(){
  raf=0;if(!visible()||!ctx) return;
  const p=prov(),n=28,lv=(p&&p.getLevels)?p.getLevels(n):new Array(n).fill(0);
  const w=viz.width,h=viz.height,bw=w/n;
  ctx.clearRect(0,0,w,h);
  const g=ctx.createLinearGradient(0,h,0,0);g.addColorStop(0,'rgba(79,216,255,.15)');g.addColorStop(1,'rgba(255,255,255,.95)');
  ctx.fillStyle=g;
  for(let i=0;i<n;i++){
    bars[i]=(bars[i]||0)+((lv[i]||0)-(bars[i]||0))*.35;                 // smussatura
    const bh=Math.max(3,bars[i]*h);
    const x=i*bw+2,r=Math.min(3,(bw-4)/2);
    ctx.beginPath();ctx.roundRect?ctx.roundRect(x,h-bh,bw-4,bh,r):ctx.rect(x,h-bh,bw-4,bh);ctx.fill();
  }
  raf=requestAnimationFrame(draw);
}

N.modules.media={init(){
  const page=document.querySelector('.page[data-page="media"]');
  cover=el('div',{class:'cover','data-playing':'0'});
  title=el('b');artist=el('span');album=el('span');
  cur=el('span',{text:'0:00'});dur=el('span',{text:'0:00'});fill=el('i');
  bar=el('div',{class:'mbar',role:'slider','aria-label':'Posizione','aria-valuemin':'0','aria-valuemax':'100',tabindex:'0'},fill);
  const mk=(n,label,fn,cls)=>{const b=el('button',{type:'button',class:'ib '+(cls||''),'aria-label':label,title:label},icon(n));b.addEventListener('click',fn);return b;};
  play=mk('play','Riproduci',()=>cmd('toggle'),'play');
  viz=el('canvas',{class:'mviz',width:'480',height:'52','aria-hidden':'true'});
  lyr=el('div',{class:'lyrics','aria-live':'off'});
  page.append(el('div',{class:'media'},
    cover,el('div',{class:'minfo'},title,artist,album,
      el('div',{class:'mctl'},mk('prev','Precedente',()=>cmd('prev')),play,mk('next','Successivo',()=>cmd('next')))),
    el('div',{class:'mprog'},cur,bar,dur),viz,lyr));
  try{ctx=viz.getContext&&viz.getContext('2d');}catch(e){ctx=null;}

  const seekAt=e=>{const r=bar.getBoundingClientRect();if(r.width>0) cmd('seek',N.clamp((e.clientX-r.left)/r.width,0,1));};
  let drag=false;
  bar.addEventListener('pointerdown',e=>{drag=true;seekAt(e);bar.setPointerCapture&&bar.setPointerCapture(e.pointerId);});
  bar.addEventListener('pointermove',e=>{if(drag) seekAt(e);});
  bar.addEventListener('pointerup',()=>{drag=false;});
  bar.addEventListener('keydown',e=>{
    const m=N.state.media;if(!m) return;
    if(e.key==='ArrowRight') cmd('seek',N.clamp((m.position+5)/m.duration,0,1));
    if(e.key==='ArrowLeft') cmd('seek',N.clamp((m.position-5)/m.duration,0,1));
  });

  N.bus.on('state:media',m=>{if(m&&m.track){paint(m);}else paintEmpty();});
  N.bus.on('tab',loopMaybe);N.bus.on('level',loopMaybe);
  if(N.state.media) {lastIdx=-2;paint(N.state.media);} else paintEmpty();
}};
})(window.AykoNotch);
