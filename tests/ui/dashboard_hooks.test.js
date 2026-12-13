// Percorso: tests/ui/dashboard_hooks.test.js
// Test degli hook iniettati nella Dashboard (jsdom, bridge simulato). Esecuzione: npm i jsdom && node tests/ui/dashboard_hooks.test.js
const {JSDOM}=require('jsdom');const assert=require('assert');const fs=require('fs');const path=require('path');
const SRC=fs.readFileSync(path.join(__dirname,'..','..','assets','ayko_dashboard_hooks.js'),'utf8');
const FIXTURE=`<body><div class="top-right"><button class="icon-btn" aria-label="Impostazioni"></button>
<button class="icon-btn ghost" aria-label="Riduci a icona"></button><button class="icon-btn ghost" aria-label="Chiudi"></button></div></body>`;
const REPORT={uptime_s:120,state:{phase:'idle',llm:'offline',listening:false,focus:true,error:'Microfono: no device'},
  components:{llm:{status:'offline',model:'qwen3:1.7b',warm:false,last_source:'fallback'},tts:{available:false},audio:{model_loaded:false}},
  queue:{pending:1,max:5},tools:[{name:'open_app',capability:'process.launch',loaded:true,confirm:false},{name:'google',capability:'workspace.mail_calendar',loaded:false,confirm:false},{name:'close_app',capability:'process.terminate',loaded:true,confirm:true}],
  events:[{time:1,category:'state',level:'info',message:'idle -> listening',fields:{}},{time:2,category:'log',level:'error',message:'Ollama giù',fields:{logger:'LLM'}}]};
function boot({confirmAnswer=true}={}){
  const calls=[];
  const dom=new JSDOM(FIXTURE,{runScripts:'outside-only',url:'http://localhost/',pretendToBeVisual:true});
  const w=dom.window;
  w.aykoBridge={requestWindow:a=>calls.push(['requestWindow',a]),getDiagnostics:cb=>cb(JSON.stringify(REPORT))};
  w.showConfirm=msg=>{calls.push(['confirm',msg]);return Promise.resolve(confirmAnswer);};
  w.eval(SRC);
  return {w,d:w.document,calls};
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const tests=[];const T=(n,f)=>tests.push([n,f]);
T('monta Diagnostica e Spegni prima di Riduci a icona',async t=>{const ids=[...t.d.querySelectorAll('.top-right > *')].map(e=>e.id||e.getAttribute('aria-label'));assert.deepEqual(ids,['Impostazioni','aykoDiagBtn','aykoPowerBtn','Riduci a icona','Chiudi']);});
T('doppia iniezione non duplica i pulsanti',async t=>{t.w.__aykoDashboardHooks=false;t.w.eval(SRC);assert.equal(t.d.querySelectorAll('#aykoPowerBtn').length,1);});
T('Spegni: conferma sì -> quit',async t=>{t.d.getElementById('aykoPowerBtn').click();await sleep(5);assert.equal(t.calls[0][0],'confirm');assert.ok(/Spegnere AYKO/.test(t.calls[0][1]));assert.deepEqual(t.calls[1],['requestWindow','quit']);});
T('Spegni: conferma no -> nessuna azione',async()=>{const t=boot({confirmAnswer:false});t.d.getElementById('aykoPowerBtn').click();await sleep(5);assert.equal(t.calls.filter(c=>c[0]==='requestWindow').length,0);});
T('Riduci e Chiudi mappati sulle azioni finestra',async t=>{t.d.querySelector('[aria-label="Riduci a icona"]').click();t.d.querySelector('.icon-btn.ghost[aria-label="Chiudi"]').click();await sleep(5);assert.deepEqual(t.calls.filter(c=>c[0]==='requestWindow'),[['requestWindow','minimize_dashboard'],['requestWindow','hide_dashboard']]);});
T('Diagnostica: pannello con stato, strumenti ed eventi (più recente in alto)',async t=>{t.d.getElementById('aykoDiagBtn').click();await sleep(5);const ov=t.d.getElementById('aykoDiagOverlay');assert.ok(ov);const text=ov.textContent;assert.ok(text.includes('LLM')&&text.includes('offline'));assert.ok(text.includes('qwen3:1.7b'));assert.ok(text.includes('non disponibile'));assert.ok(text.includes('modello Vosk mancante'));assert.ok(text.includes('google')&&text.includes('NON caricato'));assert.ok(text.includes('close_app (conferma)'));assert.ok(text.indexOf('Ollama giù')<text.indexOf('idle -> listening'));assert.ok(text.includes('Microfono: no device'));});
T('Diagnostica: Copia report usa la clipboard; Esc chiude',async t=>{let copied='';Object.defineProperty(t.w.navigator,'clipboard',{value:{writeText:s=>{copied=s;return Promise.resolve();}}});t.d.getElementById('aykoDiagBtn').click();await sleep(5);const copyBtn=[...t.d.querySelectorAll('#aykoDiagOverlay button')].find(b=>b.textContent==='Copia report');copyBtn.click();await sleep(5);assert.equal(JSON.parse(copied).uptime_s,120);assert.equal(copyBtn.textContent,'Copiato');t.d.dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Escape'}));assert.equal(t.d.getElementById('aykoDiagOverlay'),null);});
T('Diagnostica: Aggiorna ricrea un solo overlay',async t=>{t.d.getElementById('aykoDiagBtn').click();await sleep(5);[...t.d.querySelectorAll('#aykoDiagOverlay button')].find(b=>b.textContent==='Aggiorna').click();await sleep(5);assert.equal(t.d.querySelectorAll('#aykoDiagOverlay').length,1);});
T('Diagnostica: testo degli eventi inserito come testo, non HTML',async()=>{const t=boot();const evil={...REPORT,events:[{time:1,category:'log',level:'error',message:'<img src=x onerror=alert(1)>',fields:{}}]};t.w.aykoBridge.getDiagnostics=cb=>cb(JSON.stringify(evil));t.d.getElementById('aykoDiagBtn').click();await sleep(5);assert.equal(t.d.querySelectorAll('#aykoDiagOverlay img').length,0);assert.ok(t.d.getElementById('aykoDiagOverlay').textContent.includes('<img src=x'));});
(async()=>{let fail=0;for(const[n,f]of tests){const t=boot();try{await f(t);console.log('ok   '+n);}catch(e){fail++;console.log('FAIL '+n+'\n     '+(e.message||e).split('\n').slice(0,3).join('\n     '));}t.w.close();}console.log(`${tests.length-fail}/${tests.length}`);process.exit(fail?1:0);})();
