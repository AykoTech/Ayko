/* Percorso: assets/notch/js/spring.js
 * Motore a molla (sotto-smorzato: leggero overshoot "elastico") e Sizer dell'isola.
 * Il Sizer anima width/height/radius e tiene allineata la maschera click-through di Python:
 * in espansione la maschera viene allargata PRIMA (con margine per l'overshoot), a riposo torna esatta. */
(function(N){'use strict';
N.Spring=class Spring{
  constructor(x,{k=330,c=26,m=1}={}){this.x=x;this.v=0;this.t=x;this.k=k;this.c=c;this.m=m;}
  to(t){this.t=t;}
  snap(t){this.x=this.t=t===undefined?this.t:t;this.v=0;}
  step(dt){
    const n=Math.max(1,Math.ceil(dt/0.004)),h=dt/n;
    for(let i=0;i<n;i++){const a=(-this.k*(this.x-this.t)-this.c*this.v)/this.m;this.v+=a*h;this.x+=this.v*h;}
    return this.x;
  }
  get settled(){return Math.abs(this.x-this.t)<0.25&&Math.abs(this.v)<3;}
};

N.createSizer=function({island,report,margin=14}){
  const sw=new N.Spring(0),sh=new N.Spring(0),sr=new N.Spring(0,{k:260,c:30});
  let raf=0,last=0,inited=false,settleT=0,want={w:0,h:0,r:0},sent={w:0,h:0};
  const paint=()=>{
    island.style.width=sw.x.toFixed(2)+'px';
    island.style.height=sh.x.toFixed(2)+'px';
    island.style.borderRadius=Math.max(0,sr.x).toFixed(2)+'px';
  };
  const send=(w,h,r,m)=>{sent={w,h};report(w,h,r,m);};
  function frame(ts){
    const dt=Math.min(.034,((ts-last)/1000)||.016);last=ts;
    sw.step(dt);sh.step(dt);sr.step(dt);paint();
    if(sw.settled&&sh.settled&&sr.settled){
      [sw,sh,sr].forEach(s=>s.snap());paint();raf=0;
      send(want.w,want.h,want.r,0);          // riposo: maschera esatta
    }else raf=requestAnimationFrame(frame);
  }
  return{
    to(w,h,r,instant){
      if(w===want.w&&h===want.h&&r===want.r&&inited) return;
      const grow=w>want.w||h>want.h;
      want={w,h,r};
      if(!inited||instant||N.reducedMotion){
        inited=true;[sw,sh,sr].forEach((s,i)=>s.snap([w,h,r][i]));paint();send(w,h,r,0);return;
      }
      if(grow) send(Math.max(w,sent.w),Math.max(h,sent.h),r,margin);   // maschera larga prima dell'animazione
      sw.to(w);sh.to(h);sr.to(r);
      if(!raf){last=performance.now();raf=requestAnimationFrame(frame);}
    },
    reportNow(){send(want.w,want.h,want.r,raf?margin:0);},
    get target(){return {...want};},
    get busy(){return !!raf;}
  };
};
})(window.AykoNotch);
