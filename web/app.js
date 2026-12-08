"use strict";
const $ = id => document.getElementById(id);
const shapes = {
 headphones:'M3 13v-2a9 9 0 0 1 18 0v6a3 3 0 0 1-3 3h-2 M3 12h3v7H4a1 1 0 0 1-1-1z M18 12h3v6h-3z',
 grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 receipt:'M5 3l2 1 2-1 3 1 3-1 2 1 2-1v18l-2-1-2 1-3-1-3 1-2-1-2 1z M8 8h8 M8 12h8 M8 16h5',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z M12 6v6l4 2',
 cards:'M6 6h14v14H6z M3 15V3h12 M10 11h6 M10 15h4',
 external:'M13 4h7v7 M20 4l-9 9 M10 5H5a1 1 0 0 0-1 1v13h14v-6',
 store:'M3 10l2-6h14l2 6 M4 11v9h16v-9 M3 10q2 4 5 0 2 4 5 0 3 4 5 0 2 2 3 0 M8 20v-6h6v6',
 boxes:'M2 8l5-3 5 3-5 3z M2 8v6l5 3 5-3V8 M7 11v6 M12 11l5-3 5 3-5 3z M12 11v6l5 3 5-3v-6 M17 14v6',
 radio:'M3 9v6 M7 5v14 M12 3v18 M17 7v10 M21 9v6',
 phone:'M6 3l4 4-2 3c1 3 3 5 6 6l3-2 4 4c-1 4-5 4-9 2-5-2-8-6-10-12 0-3 1-5 4-5z',
 chat:'M4 4h16q1 0 1 2v9q0 2-2 2H9l-5 4v-4H3V6q0-2 1-2z M7 9h10 M7 12h6',
 basket:'M3 10h18l-2 10H5z M7 10l4-7 M17 10l-4-7 M9 13v4 M15 13v4',
 send:'M3 11l18-8-6 18-3-8-9-2z M12 13l9-10',
 mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v4 M8 22h8',
 volume:'M3 9h4l5-5v16l-5-5H3z M16 8a6 6 0 0 1 0 8 M19 5a10 10 0 0 1 0 14',
};
function icon(name){return '<i data-icon="'+name+'" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="'+shapes[name]+'"/></svg></i>';}
document.querySelectorAll('i[data-icon]').forEach(e=>e.outerHTML=icon(e.dataset.icon));
const esc = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = x => '₹'+Number(x).toLocaleString('en-IN',{maximumFractionDigits:2});
const empty = (symbol,title,sub) => '<div class="empty">'+icon(symbol)+'<strong>'+esc(title)+'</strong>'+esc(sub)+'</div>';
const table = (heads,rows) => '<table><thead><tr>'+heads.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
let modeChosen=false, info, call=null, page='desk', busy=false, recognition=null, capture=null, playback=null, voiceLoop=false, speechGeneration=0, stock={}, timer;
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
function notice(text){$('notice').textContent=text;$('notice').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('notice').hidden=true,5500);}
async function api(path,body){
 const res=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await res.json(); if(!res.ok){const e=new Error(data.error||'Request failed');e.status=res.status;throw e;}return data;
}
function chosen(){return info.retailers.find(r=>r.Retailer_ID===$('retailer').value);}
function active(){return !!call&&!call.outcome;}
function populateDesk(){
 const old=$('retailer').value;
 $('retailer').innerHTML=info.retailers.map(r=>'<option value="'+esc(r.Retailer_ID)+'">'+esc(r.Retailer_ID+' · '+r.Retailer_Name+(r.blocked?' · Do not call':''))+'</option>').join('');
 $('retailer').value=call?.retailer||old||'R002';
 $('mRetail').textContent=info.retailers.filter(r=>!r.blocked).length;
 $('mDist').textContent=info.distributors.length;$('mOrders').textContent=info.orders;
 $('distributor').innerHTML=info.distributors.map(d=>'<option>'+esc(d)+'</option>').join('');
 $('mode').querySelector('[value="local"]').disabled=!info.local_speech;
 $('mode').querySelector('[value="sarvam"]').disabled=!info.cloud_speech;
 if(!modeChosen)$('mode').value=info.cloud_speech?'sarvam':(!Recognition&&info.local_speech?'local':'browser');
 render();
}
function render(){
 const r=chosen(),live=active(),done=!!call?.outcome;
 const ds=[['Location',r.City],['Distributor',r.Distributor_ID],['Language',call?.language||r.Preferred_Language],['Call window',r.Preferred_Calling_Window+' IST']];
 $('retailerDetails').innerHTML='<dl>'+ds.map(([k,v])=>'<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>').join('')+'</dl><div class="outlet-tag"><span class="dot"></span>'+esc(r.blocked?'Do not call':r.Outlet_Type+' · '+r.Synthetic_Contact_ID)+'</div>';
 $('retailer').disabled=live||busy;
 $('start').innerHTML=icon('phone')+' '+(live?'End call':done?'New call':'Start call');$('start').disabled=busy||(!live&&r.blocked);
 $('studioStatus').textContent=live?'Connected':done?'Completed':'Standby';
 $('callTitle').textContent=live?(call.verified?'Conversation live':'Verifying outlet'):done?({ordered:'Order confirmed',callback:'Callback recorded',opt_out:'Calls stopped',complaint:'Complaint recorded',human:'Handoff recorded'}[call.outcome]||'Call complete'):'Ready to call';
 $('callSub').textContent=r.Retailer_Name+' · '+(call?.language||r.Preferred_Language);
 $('turnCount').textContent=call?call.transcript.length+' messages':'';
 $('transcript').innerHTML=call?call.transcript.map(m=>'<div class="turn '+esc(m.speaker)+'"><header>'+esc(m.speaker==='agent'?'Marico assistant':'Retailer')+'</header><p lang="'+esc(info.languages[m.language])+'">'+esc(m.text)+'</p></div>').join(''):empty('chat','Conversation will appear here','Start a call to hear the agent’s greeting.');
 $('transcript').scrollTop=$('transcript').scrollHeight;
 $('reply').disabled=$('send').disabled=!live||busy;
 $('play').disabled=!call||busy;
 $('mic').disabled=!live||busy||($('mode').value==='browser'&&!Recognition)||($('mode').value==='sarvam'&&!info.cloud_speech);
 const lines=call?.lines||[];$('basketCount').textContent=lines.length+' '+(lines.length===1?'line':'lines');
 $('basket').innerHTML=lines.length?lines.map(x=>'<div class="basket-line"><div>'+esc(x.product)+'<small>'+esc(x.pack+' · '+x.quantity+' × '+money(x.unit_price_inr))+'</small></div><b>'+money(x.line_value_inr)+'</b></div>').join('')+'<div class="total"><span>'+(call.order?'Confirmed total':'Draft total')+'</span>'+money(call.total)+'</div>'+(call.order?download(call.order):''):empty('basket','No items yet','Products appear as the retailer orders.');
 const examples=live?({identity:['Yes','Wrong number'],suggestion:['Yes','Speak English','Parachute 500 ml, 6 pieces'],cross:['No thanks','Yes'],review:['Confirm order','Make it 15'],alternative:['Yes','No thanks'],quantity:['6 packs','Review order'],disambiguate:call.pending?.slice(0,4),shopping:['Parachute 500 ml, 6 pieces','Review order'],callback_offer:['Yes, call tomorrow evening','No thanks'],repeat:['Yes','No']}[call.phase]||[]):[];
 $('hints').innerHTML=examples.map(x=>'<button type="button" data-reply="'+esc(x)+'">'+esc(x)+'</button>').join('');
}
function download(o){return '<a class="download" href="/api/orders/'+encodeURIComponent(o.order_id)+'" download>Download order JSON ↓</a>';}
function voiceMsg(s){$('voiceMessage').textContent=s;}
function stopRecognition(){if(recognition){const r=recognition;recognition=null;r.onend=null;r.onresult=null;r.onerror=null;try{r.abort();}catch{}}}
function stopAudio(){speechGeneration++;window.speechSynthesis?.cancel();if(playback){playback.pause();playback=null;}document.querySelector('.studio').classList.remove('speaking');}
function micLabel(s){$('mic').querySelector('span').textContent=s;$('mic').classList.toggle('recording',s!=='Microphone');}
function stopVoice(){voiceLoop=false;stopRecognition();stopAudio();if(capture)capture.cancel();micLabel('Microphone');}
async function speak(thenListen=false){
 if(!call)return;
 stopRecognition();stopAudio();
 const generation=speechGeneration, msg=call.transcript.at(-1);
 let done=false;
 const finish=()=>{if(done||generation!==speechGeneration)return;done=true;clearTimeout(fallback);document.querySelector('.studio').classList.remove('speaking');
  // Let the room echo of the agent's last words die away before the microphone opens.
  if(thenListen&&voiceLoop&&active())setTimeout(()=>{if(generation===speechGeneration&&voiceLoop&&active())listen();},400);};
 // Some Linux voices never fire onend; start listening once the reply should have finished.
 const fallback=setTimeout(finish,2500+msg.text.length*110);
 document.querySelector('.studio').classList.add('speaking');
 const synth=window.speechSynthesis;
 const voice=synth?.getVoices().find(v=>v.lang.split(/[-_]/)[0]===call.locale.split('-')[0]);
 try{
  const cloud=$('mode').value==='sarvam'&&info.cloud_voices?.includes(call.locale);
  if(!cloud&&(voice || (!info.local_playback&&synth))){
   const u=new SpeechSynthesisUtterance(msg.text);u.lang=call.locale;if(voice)u.voice=voice;u.onend=finish;
   u.onerror=()=>{if(generation!==speechGeneration)return;voiceMsg('Playback unavailable. Read the agent’s message above.');finish();};synth.speak(u);
  }else if(cloud){
   // Network audio ends when it ends: the length-based guess above would start listening
   // while the voice was still being fetched, and listening cancels playback.
   clearTimeout(fallback);
   const ctrl=new AbortController(),giveUp=setTimeout(()=>ctrl.abort(),45000);
   playback={pause:()=>ctrl.abort()};
   try{
    const response=await fetch('/api/playback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({call:call.id,stream:true}),signal:ctrl.signal});
    if(!response.ok)throw Error('Playback unavailable');
    if(await playStream(response,generation,ctrl))finish();
   }finally{clearTimeout(giveUp);}
  }else if(info.local_playback){
   clearTimeout(fallback);
   const response=await fetch('/api/playback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({call:call.id})});
   if(!response.ok)throw Error('Playback unavailable');
   const blob=await response.blob();if(generation!==speechGeneration)return;const url=URL.createObjectURL(blob);
   const audio=new Audio(url);playback=audio;clearTimeout(fallback);audio.onended=()=>{URL.revokeObjectURL(url);finish();};await audio.play();
  }else{voiceMsg('Read the agent’s message above. Audio playback is unavailable.');finish();}
 }catch{if(generation!==speechGeneration)return;voiceMsg('Playback unavailable. Use Replay or read the transcript.');finish();}
}
function beginBrowser(){
 if(!Recognition||!active())return;
 stopRecognition();stopAudio();
 const r=new Recognition(); recognition=r;r.lang=call.locale;r.interimResults=false;r.continuous=false;
 micLabel('Stop listening');voiceMsg('Listening in '+call.language+'…');
 r.onresult=e=>{const a=e.results[0][0];recognition=null;micLabel('Microphone');voiceMsg('');sendTurn(a.transcript,a.confidence>0?a.confidence:null,true);};
 r.onerror=e=>{recognition=null;micLabel('Microphone');
  if(e.error==='no-speech'&&voiceLoop&&active()){voiceMsg('I didn’t hear anything. Listening again…');setTimeout(()=>{if(voiceLoop&&active())beginBrowser();},300);return;}
  voiceLoop=false;
  const why={'not-allowed':'Microphone permission is blocked. Allow it from the icon in Chrome’s address bar, then press Microphone.','service-not-allowed':'Chrome’s speech service is blocked on this browser.','audio-capture':'No microphone was found. Check the input device in system sound settings.','network':'Chrome’s online speech service could not be reached. It needs internet and is not available in every Chrome build.','language-not-supported':'Chrome cannot recognise '+call.language+' speech.','aborted':'Listening stopped.'}[e.error]||('Microphone error: '+e.error+'.');
  voiceMsg(why+' Type a reply'+(info.cloud_speech?', or choose Sarvam voice.':', or start the server with SARVAM_API_KEY set for Sarvam voice'+(info.local_speech?' (Local English works offline).':'.')));};
 r.onend=()=>{if(recognition===r){recognition=null;voiceLoop=false;micLabel('Microphone');voiceMsg('Listening stopped. Press Microphone to try again.');}};
 try{r.start();}catch{recognition=null;voiceLoop=false;micLabel('Microphone');voiceMsg('Could not start the microphone. Type a reply.');}
}
function toPcm16k(chunks,length,rate){
 const samples=new Float32Array(length);let offset=0;for(const chunk of chunks){samples.set(chunk,offset);offset+=chunk.length;}
 const pcm=new Int16Array(Math.floor(length*16000/rate));
 for(let i=0;i<pcm.length;i++){const a=Math.floor(i*rate/16000),b=Math.min(length,Math.floor((i+1)*rate/16000));let v=0;for(let j=a;j<b;j++)v+=samples[j];pcm[i]=Math.max(-32768,Math.min(32767,v/Math.max(1,b-a)*32767));}
 return pcm;
}
// Play 16-bit PCM as it streams in. About a second is buffered first, because Sarvam
// generates speech at roughly the speed it is spoken and can briefly fall behind.
async function playStream(response,generation,ctrl){
 const rate=+(/rate=(\d+)/.exec(response.headers.get('Content-Type')||'')?.[1]||22050);
 const ctx=new AudioContext();await ctx.resume();
 const reader=response.body.getReader();
 let carry=null,next=0,started=false,waiting=[],buffered=0;
 const stop=()=>{ctrl.abort();reader.cancel().catch(()=>{});ctx.close().catch(()=>{});};
 playback={pause:stop};
 const play=samples=>{const b=ctx.createBuffer(1,samples.length,rate);b.copyToChannel(samples,0);const src=ctx.createBufferSource();src.buffer=b;src.connect(ctx.destination);next=Math.max(next,ctx.currentTime+0.05);src.start(next);next+=b.duration;};
 const begin=()=>{started=true;waiting.forEach(play);waiting=[];voiceMsg('');};
 voiceMsg('Preparing voice…');
 try{
  for(;;){
   const {value,done}=await reader.read();
   if(generation!==speechGeneration){stop();return false;}
   if(done)break;
   let bytes=value;
   if(carry){const joined=new Uint8Array(carry.length+bytes.length);joined.set(carry);joined.set(bytes,carry.length);bytes=joined;carry=null;}
   if(bytes.length%2){carry=bytes.slice(-1);bytes=bytes.slice(0,-1);}
   if(!bytes.length)continue;
   const ints=new Int16Array(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.length)),samples=new Float32Array(ints.length);
   for(let i=0;i<ints.length;i++)samples[i]=ints[i]/32768;
   if(started)play(samples);else{waiting.push(samples);buffered+=samples.length/rate;if(buffered>=1)begin();}
  }
  if(!started)begin();
  // Wait for the last scheduled audio to finish, unless a newer reply takes over.
  const deadline=performance.now()+(next-ctx.currentTime)*1000+3000;  // a suspended context must not hang the call
  while(ctx.currentTime<next&&performance.now()<deadline){if(generation!==speechGeneration){stop();return false;}await new Promise(r=>setTimeout(r,100));}
  ctx.close().catch(()=>{});playback=null;
  return generation===speechGeneration;
 }catch(e){stop();if(generation!==speechGeneration)return false;throw e;}
}
function listen(){if($('mode').value==='sarvam')act(sarvamListen)();else beginBrowser();}
// Hands-free turn: record until the retailer pauses, transcribe with Sarvam, send the reply.
async function sarvamListen(){
 if(!active()||capture)return;
 stopAudio();
 let stream;
 try{stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});}
 catch(e){voiceLoop=false;voiceMsg(e.name==='NotAllowedError'?'Microphone permission is blocked. Allow it from the icon in Chrome’s address bar.':'No microphone was found. Check the input device in system sound settings.');return;}
 if(!active()||page!=='desk'){stream.getTracks().forEach(t=>t.stop());return;}
 const ctx=new AudioContext(),rate=ctx.sampleRate,source=ctx.createMediaStreamSource(stream),input=ctx.createScriptProcessor(4096,1,1);
 const mute=ctx.createGain();mute.gain.value=0;source.connect(input);input.connect(mute);mute.connect(ctx.destination);
 const chunks=[],pre=[],calib=[];let length=0,ended=false,noise=0,heard=false,quiet=0,waited=0,run=0;
 const chunkSec=4096/rate;
 const cleanUp=()=>{ended=true;input.onaudioprocess=null;source.disconnect();input.disconnect();mute.disconnect();stream.getTracks().forEach(t=>t.stop());ctx.close();capture=null;micLabel('Microphone');};
 const finish=async()=>{
  if(ended)return;cleanUp();
  if(!heard){voiceMsg('I didn’t hear anything. Listening again…');if(voiceLoop&&active())setTimeout(listen,300);return;}
  voiceMsg('Transcribing with Sarvam…');
  try{
   const res=await fetch('/api/transcribe?call='+encodeURIComponent(call.id),{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:toPcm16k(chunks,length,rate)});
   const d=await res.json();if(!res.ok)throw Error(d.error);
   if(!d.text){voiceMsg('No words detected. Listening again…');if(voiceLoop&&active())setTimeout(listen,300);return;}
   voiceMsg('');await sendTurn(d.text,null,true);
  }catch(e){voiceLoop=false;voiceMsg(e.message+' Type a reply, or switch to Browser voice.');}
 };
 input.onaudioprocess=e=>{
  if(ended)return;
  const x=new Float32Array(e.inputBuffer.getChannelData(0));let sum=0;for(const v of x)sum+=v*v;const rms=Math.sqrt(sum/x.length);
  // Noise floor: the quietest of the first three frames, so an echo of the agent's voice does not set it.
  if(calib.length<3){calib.push(rms);if(calib.length===3)noise=Math.min(...calib);return;}
  const threshold=Math.max(0.015,noise*3);
  if(!heard){
   pre.push(x);if(pre.length>6)pre.shift();waited+=chunkSec;
   run=rms>threshold?run+1:0;
   if(!run)noise=0.95*noise+0.05*rms;
   // About a quarter-second of sustained sound starts a turn: a click, a breath or an echo tail does not.
   if(run>=3){heard=true;for(const p of pre){chunks.push(p);length+=p.length;}voiceMsg('Hearing you…');}
   else if(waited>10)finish();
   return;
  }
  chunks.push(x);length+=x.length;
  quiet=rms<threshold?quiet+chunkSec:0;
  if(quiet>1.1||length/rate>20)finish();
 };
 capture={finish,cancel:cleanUp};micLabel('Stop listening');voiceMsg('Listening in '+call.language+' (Sarvam)…');
}
async function localMic(){
 if(capture){await capture.finish();return;}
 stopAudio();
 const stream=await navigator.mediaDevices.getUserMedia({audio:true});
 if(!active()||page!=='desk') {stream.getTracks().forEach(t=>t.stop());return;}
 const ctx=new AudioContext();const source=ctx.createMediaStreamSource(stream), input=ctx.createScriptProcessor(4096,1,1);
 const chunks=[];let length=0,ended=false,limit;
 const silence=ctx.createGain();silence.gain.value=0;
 source.connect(input);input.connect(silence);silence.connect(ctx.destination);
 input.onaudioprocess=e=>{const x=new Float32Array(e.inputBuffer.getChannelData(0));chunks.push(x);length+=x.length;};
 const rate=ctx.sampleRate;
 const cleanUp=()=>{ended=true;clearTimeout(limit);source.disconnect();input.disconnect();silence.disconnect();stream.getTracks().forEach(t=>t.stop());ctx.close();capture=null;micLabel('Microphone');};
 const finish=async()=>{if(ended)return;cleanUp();voiceMsg('Transcribing locally…');
  const samples=new Float32Array(length);let offset=0;for(const chunk of chunks){samples.set(chunk,offset);offset+=chunk.length;}
  const pcm=new Int16Array(Math.floor(length*16000/rate));for(let i=0;i<pcm.length;i++){const a=Math.floor(i*rate/16000),b=Math.min(length,Math.floor((i+1)*rate/16000));let v=0;for(let j=a;j<b;j++)v+=samples[j];pcm[i]=Math.max(-32768,Math.min(32767,v/Math.max(1,b-a)*32767));}
  try{const res=await fetch('/api/transcribe?engine=local',{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:pcm});const d=await res.json();if(!res.ok)throw Error(d.error);$('reply').value=d.text;voiceMsg(d.text?'Check the transcript, then send your reply.':'No words detected. Record again or type a reply.');$('reply').focus();}
  catch(e){voiceMsg(e.message);}
 };
 capture={finish,cancel:cleanUp};micLabel('Finish recording');voiceMsg('Recording English locally. Press Finish recording when done.');limit=setTimeout(finish,23000);
}
async function sendTurn(text,confidence=null,fromVoice=false){
 if(!active()||busy||!text.trim())return;
 if(!fromVoice)stopVoice();busy=true;render();
 const payload={text,confidence,version:call.version,token:crypto.randomUUID()};
 try{
  // Retry a lost response with the same token so confirmed stock is debited once.
  try{call=await api('calls/'+call.id+'/turn',payload);}catch(e){if(e.status)throw e;call=await api('calls/'+call.id+'/turn',payload);}
  $('reply').value='';voiceMsg('');
  if(call.outcome){voiceLoop=false;info=await api('desk');populateDesk();}
  speak(fromVoice&&voiceLoop);
 }catch(e){notice(e.message);if(e.status===409)call=await api('calls/'+call.id);}
 finally{busy=false;render();if(!fromVoice&&active())$('reply').focus();}
}
async function start(){
 if(busy)return;
 if(active()){stopVoice();busy=true;render();try{call=await api('calls/'+call.id+'/end',{});voiceMsg('');}finally{busy=false;render();}return;}
 stopVoice();busy=true;render();
 try{call=await api('calls',{retailer:chosen().Retailer_ID});sessionStorage.setItem('tradevoice-call',call.id);
  voiceLoop=$('mode').value==='sarvam'||($('mode').value==='browser'&&!!Recognition);
  voiceMsg(voiceLoop?'The agent will listen after its greeting. You can also type a reply.':'Use the microphone or type a retailer reply.');speak(voiceLoop);}
 catch(e){notice(e.message);}finally{busy=false;render();}
}
async function catalog(){const dist=$('distributor').value;const response=await api('stock?distributor='+encodeURIComponent(dist));if(dist!==$('distributor').value)return;stock=response;drawCatalog();}
function drawCatalog(){
 const q=$('productSearch').value.trim().toLowerCase();
 const rows=info.products.filter(p=>[p.SKU_ID,p.Product_Name,p.Pack_Size,p.Brand].join(' ').toLowerCase().includes(q)).map(p=>[esc(p.SKU_ID),esc(p.Product_Name)+'<small>'+esc(p.Category)+'</small>',esc(p.Pack_Size),money(p.Distributor_Billing_Price_INR),money(p.MRP_INR),'<span class="'+(stock[p.SKU_ID]?'':'stockout')+'">'+(stock[p.SKU_ID]||0)+'</span>']);
 $('catalogTable').innerHTML=rows.length?table(['SKU','Product','Pack','Billing price','MRP','Units available'],rows):empty('grid','No matching products','Try another SKU or brand.');
}
async function drawScenarios(){
 const list=await api('scenarios');$('scenarioList').innerHTML=list.map(x=>'<article class="panel scenario"><small>'+esc(x.Scenario_ID)+'</small><h2>'+esc(x.Scenario_Name)+'</h2><p>'+esc(x.Retailer_Statement_or_Setup)+'</p><details><summary>Evaluation criteria</summary>'+esc(x.Expected_Agent_Behaviour)+' '+esc(x.Pass_Criteria)+'</details></article>').join('');
}
async function navigate(name){
 page=name;document.querySelectorAll('.page').forEach(s=>s.hidden=s.id!==name);document.querySelectorAll('[data-page]').forEach(b=>{b.classList.toggle('active',b.dataset.page===name);if(b.dataset.page===name)$('crumb').innerHTML='Workspace <b>/</b> '+esc(b.textContent);});
 if(name!=='desk')stopVoice();
 if(name==='catalog')await catalog();
 if(name==='scenarios'&&!$('scenarioList').childElementCount)await drawScenarios();
 if(name==='orders'){const list=await api('orders');$('ordersList').innerHTML=list.length?table(['Order','Outlet','Distributor','Value','Record'],list.map(o=>[esc(o.order_id)+'<small>'+esc(o.confirmed_at)+'</small>',esc(o.retailer_id),esc(o.distributor_id),money(o.order_value_inr),download(o)])):empty('receipt','No confirmed orders','Complete a read-back and confirm an order in the call desk.');}
 if(name==='tasks'){const list=await api('tasks');$('taskList').innerHTML=list.length?table(['Outlet','Type','Retailer request','Logged at'],list.map(t=>[esc(t.retailer),esc(t.kind),esc(t.note),esc(t.created)])):empty('clock','No follow-ups','Requests recorded during calls will appear here.');}
}
function act(fn){return (...args)=>Promise.resolve(fn(...args)).catch(e=>notice(e.message));}
$('start').onclick=act(start);$('replyForm').onsubmit=e=>{e.preventDefault();act(sendTurn)($('reply').value);};
$('hints').onclick=e=>{if(e.target.dataset.reply)act(sendTurn)(e.target.dataset.reply);};
$('retailer').onchange=()=>{call=null;sessionStorage.removeItem('tradevoice-call');stopVoice();voiceMsg('');render();};
$('play').onclick=()=>{stopVoice();speak();};$('mode').onchange=()=>{modeChosen=true;stopVoice();voiceMsg('');render();};
$('mic').onclick=act(async()=>{if($('mode').value==='local'){await localMic();return;}if($('mode').value==='sarvam'){if(capture||voiceLoop){stopVoice();voiceMsg('Listening stopped.');return;}voiceLoop=true;await sarvamListen();return;}if(recognition||voiceLoop){stopVoice();voiceMsg('Listening stopped.');return;}voiceLoop=true;beginBrowser();});
document.querySelectorAll('[data-page]').forEach(b=>b.onclick=act(()=>navigate(b.dataset.page)));
$('productSearch').oninput=drawCatalog;$('distributor').onchange=act(catalog);$('draw').onclick=act(drawScenarios);
for(let i=0;i<136;i++){const b=document.createElement('b');const env=.18+.82*Math.abs(Math.sin(i*.045+.1)*Math.cos(i*.095));b.style.setProperty('--h',(3+54*env*(.27+.73*Math.abs(Math.sin(i*1.51))))+'px');b.style.setProperty('--d',(-i*.057)+'s');$('wave').append(b);}
act(async()=>{info=await api('desk');const saved=sessionStorage.getItem('tradevoice-call');if(saved){try{call=await api('calls/'+saved);}catch{sessionStorage.removeItem('tradevoice-call');}}populateDesk();})();
