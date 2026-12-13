/* Percorso: assets/notch/js/modules/hud.js
 * HUD volume/luminosità nella pillola (sostituisce l'HUD di sistema). Solo UI: qualunque provider chiama
 * N.hud.show('volume'|'brightness', 0..100). Le scorciatoie Alt+↑/↓ (volume) e Alt+PagSu/PagGiù (luminosità)
 * valgono solo con la finestra a fuoco e servono ai test. */
(function(N){'use strict';
const H=N.hud={values:{volume:50,brightness:70},_t:0};
H.show=function(kind,value,ttl=1600){
  if(kind!=='volume'&&kind!=='brightness') return;
  const v=Math.round(N.clamp(Number(value),0,100));
  H.values[kind]=v;clearTimeout(H._t);
  N.setState('hud',{kind,value:v});
  H._t=setTimeout(H.hide,ttl);
};
H.step=function(kind,delta){H.show(kind,(H.values[kind]??50)+delta);};
H.hide=function(){clearTimeout(H._t);if(N.state.hud) N.setState('hud',null);};
N.modules.hud={init(){
  addEventListener('keydown',e=>{
    if(!e.altKey) return;
    const map={ArrowUp:['volume',5],ArrowDown:['volume',-5],PageUp:['brightness',5],PageDown:['brightness',-5]}[e.key];
    if(map){e.preventDefault();H.step(map[0],map[1]);}
  });
}};
})(window.AykoNotch);
