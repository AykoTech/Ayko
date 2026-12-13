/* Percorso: assets/notch/js/mock.js
 * Provider SIMULATI (media, agenti, sistema, shelf) per provare ogni stato senza backend.
 * Rispettano lo stesso contratto dei provider reali: spingono dati con N.setState(...), ricevono comandi con
 * command(), emettono eventi sul bus. Per collegare la logica vera: impostare config.mock=false e registrare
 * i provider reali in N.providers.{media,agents,system} (vedi README in fondo a questo file).
 * I testi dei brani sono inventati: nessun contenuto protetto da copyright. */
(function(N){'use strict';
const TRACKS=[
  {title:'Neon Drift',artist:'Aurora Vale',album:'Night Circuit',dur:214,hue:[198,286],lyrics:[
    [0,'♪'],[10,'Luci lente sul viale'],[22,'il motore canta piano'],[36,'ogni insegna è un respiro'],[50,'e la notte è già lontana'],
    [66,'♪'],[80,'corriamo senza meta'],[96,'dove il cielo si fa rete'],[112,'resta qui, resta accesa'],[130,'♪']]},
  {title:'Soft Static',artist:'Ilex Park',album:'Paper Weather',dur:187,hue:[28,330],lyrics:[
    [0,'♪'],[8,'Un fruscio tra le stanze'],[20,'la polvere si ferma'],[34,'conto le ore a metà'],[48,'tu spegni la radio'],
    [62,'♪'],[76,'domani sarà un’altra frequenza'],[94,'ma adesso resta il rumore'],[110,'♪']]},
  {title:'Glass Harbor',artist:'Mareo',album:'Low Tide Club',dur:243,hue:[160,215],lyrics:[
    [0,'♪'],[12,'Il molo è di vetro stasera'],[26,'le barche sognano a vuoto'],[44,'una luce traccia la rotta'],[60,'e il mare rimette in ordine il tempo'],
    [80,'♪'],[96,'non serve una mappa'],[114,'basta seguire il riflesso'],[136,'♪']]}
];
let timers=[];
const later=(fn,ms)=>{const t=setTimeout(fn,ms);timers.push(t);return t;};

/* ---------------- MEDIA ---------------- */
function mockMedia(){
  let idx=0,playing=false,pos=0,iv=0;
  const push=()=>N.setState('media',{track:TRACKS[idx],index:idx,playing,position:pos,duration:TRACKS[idx].dur});
  function tick(){pos+=.25;if(pos>=TRACKS[idx].dur){idx=(idx+1)%TRACKS.length;pos=0;}push();}
  function setPlaying(v){playing=v;clearInterval(iv);if(v) iv=setInterval(tick,250);push();}
  const api={
    command(c,a){
      if(c==='toggle') setPlaying(!playing);
      else if(c==='play') setPlaying(true);
      else if(c==='pause') setPlaying(false);
      else if(c==='next'){idx=(idx+1)%TRACKS.length;pos=0;push();}
      else if(c==='prev'){if(pos>3) pos=0;else idx=(idx-1+TRACKS.length)%TRACKS.length,pos=0;push();}
      else if(c==='select'){idx=N.clamp(a|0,0,TRACKS.length-1);pos=0;push();}
      else if(c==='seek'){pos=N.clamp(a,0,1)*TRACKS[idx].dur;push();}
    },
    getLevels(n){
      const t=performance.now()/1000,out=new Array(n);
      for(let i=0;i<n;i++){
        const v=playing?(.25+.75*Math.abs(Math.sin(t*(1.6+i*.17)+i)))*(.55+.45*Math.sin(t*.9+i*.42)):0;
        out[i]=N.clamp(v*(1-i/(n*1.6)),0,1);
      }
      return out;
    },
    _push:push,_set:setPlaying
  };
  return api;
}

/* ---------------- AGENTI AI ---------------- */
function mockAgents(){
  const list=[{id:'claude',name:'Claude Code'},{id:'codex',name:'Codex'},{id:'opencode',name:'OpenCode'}]
    .map(a=>({...a,status:'idle',task:'',progress:0,approval:null}));
  const api={speed:1};            // moltiplicatore dei ritardi (i test lo abbassano)
  const push=()=>N.setState('agents',list.map(a=>({...a})));
  const get=id=>list.find(a=>a.id===id);
  const set=(id,patch,ev)=>{const a=get(id);Object.assign(a,patch);push();if(ev) N.bus.emit('agents:event',{type:ev,agent:{...a}});};
  const d=ms=>ms*api.speed;
  api.scenario=function(name,id='claude'){
    if(name==='reset'){timers.forEach(clearTimeout);timers=[];list.forEach(a=>Object.assign(a,{status:'idle',task:'',progress:0,approval:null}));push();return;}
    if(name==='error'){set('opencode',{status:'error',task:'Test falliti: 3 su 41',progress:.6},'error');return;}
    if(name==='approval'){set('codex',{status:'waiting',task:'',progress:.7,approval:{prompt:'Eseguire `npm run deploy` in produzione?'}},'waiting');return;}
    // scenario completo
    set(id,{status:'thinking',task:'Leggo il progetto',progress:.05,approval:null});
    later(()=>set(id,{status:'running',task:'Eseguo i test',progress:.35}),d(1400));
    later(()=>set(id,{progress:.6}),d(2600));
    later(()=>set(id,{status:'waiting',task:'',progress:.75,approval:{prompt:'Eseguire `git push origin main`?'}},'waiting'),d(3600));
  };
  api.command=function(id,action){
    const a=get(id);if(!a) return;
    if(action==='approve'&&a.status==='waiting'){
      set(id,{status:'running',task:'Pubblico le modifiche',progress:.9,approval:null});
      later(()=>set(id,{status:'done',task:'Completato',progress:1},'done'),d(1500));
      later(()=>set(id,{status:'idle',task:'',progress:0}),d(6000));
    }else if(action==='deny'&&a.status==='waiting'){
      set(id,{status:'error',task:'Operazione negata dall’utente',progress:.75,approval:null},'error');
    }else if(action==='stop'){
      set(id,{status:'idle',task:'',progress:0,approval:null});
    }else if(action==='restart'){
      set(id,{status:'idle',task:'',progress:0,approval:null});api.scenario('full',id);
    }
  };
  api._push=push;
  return api;
}

/* ---------------- SISTEMA ---------------- */
function mockSystem(){
  const N_=40,walk=(v,s,lo=0,hi=100)=>N.clamp(v+(Math.random()-.5)*s,lo,hi);
  const s={cpu:{v:22,h:Array(N_).fill(22)},ram:{v:48,h:Array(N_).fill(48)},net:{down:120,up:30,h:Array(N_).fill(120)},bat:{v:76,charging:false,h:Array(N_).fill(76)}};
  let iv=0;
  const step=()=>{
    s.cpu.v=walk(s.cpu.v,26);s.ram.v=walk(s.ram.v,3,25,92);
    s.net.down=walk(s.net.down,260,0,1500);s.net.up=walk(s.net.up,60,0,400);
    s.bat.v=N.clamp(s.bat.v-.02,5,100);
    const push=(o,v)=>{o.h=o.h.slice(1).concat(v);};
    push(s.cpu,s.cpu.v);push(s.ram,s.ram.v);push(s.net,s.net.down);push(s.bat,s.bat.v);
    N.setState('system',JSON.parse(JSON.stringify(s)));
  };
  return{start(){if(iv) return;step();iv=setInterval(step,1000);},stop(){clearInterval(iv);iv=0;},_step:step};
}

N.modules.mock={init(){
  if(!N.config.mock) return;
  if(!N.providers.media){N.providers.media=mockMedia();N.providers.media._push();if(N.config.mockAutoplay) N.providers.media.command('play');}
  if(!N.providers.agents){N.providers.agents=mockAgents();N.providers.agents._push();}
  if(!N.providers.system) N.providers.system=mockSystem();
  if(N.shelf&&!N.state.shelf.items.length) N.shelf.addMock(3,{silent:true});
}};
N.mockTracks=TRACKS;

/* README — collegare la logica reale (un provider alla volta):
 *   media   : N.providers.media  = {command(name,arg), getLevels(n)}  + N.setState('media',{track,playing,position,duration})
 *   agents  : N.providers.agents = {command(id,action)}               + N.setState('agents',[...]) + N.bus.emit('agents:event',...)
 *   system  : N.providers.system = {start(),stop()}                   + N.setState('system',{cpu,ram,net,bat})
 *   HUD     : N.hud.show('volume'|'brightness', 0..100)
 *   shelf   : eventi reali già attivi; persistenza/condivisione -> ascoltare 'state:shelf' e 'shelf:share'.
 * Poi impostare window.AYKO_NOTCH_CONFIG={mock:false,dev:false} prima di caricare gli script. */
})(window.AykoNotch);
