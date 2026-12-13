/* Percorso: assets/notch/js/modules/hud.js
 * HUD volume/luminosità/batteria nella pillola (sostituisce l'HUD di sistema). Il backend manda
 * N.hud.show('volume'|'brightness'|'battery', 0..100, extra). Le scorciatoie Alt+frecce valgono
 * solo con la finestra a fuoco e servono ai test. */
(function(N){'use strict';
const H=N.hud={values:{volume:50,brightness:70,battery:100},_t:0};
H.show=function(kind,value,extra,ttl){
  if(!['volume','brightness','battery'].includes(kind)) return;
  const v=Math.round(N.clamp(Number(value),0,100));
  H.values[kind]=v;clearTimeout(H._t);
  N.setState('hud',{kind,value:v,extra:extra||{}});
  H._t=setTimeout(H.hide,ttl||1600);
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
