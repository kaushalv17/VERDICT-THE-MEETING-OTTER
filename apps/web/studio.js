import {encodeFrame} from '/assets/framing.mjs';
import {createLibrary} from '/assets/library.js';
const refreshLibrary = createLibrary();
const $ = id => document.getElementById(id);
let socket, context, streams = [], nodes = [], pending = new Map(), seq = [0, 0], baseFrame, started, ticker;
const message = text => $('message').textContent = text;
function closeCapture() { for (const s of streams) for (const t of s.getTracks()) t.stop(); streams=[]; if(context) context.close(); context=null; clearInterval(ticker); }
async function start() {
  if (!$('consent').checked || (!$('mic').checked && !$('tab').checked)) { message('Select a source and confirm participant consent.'); return; }
  $('asr-status').textContent='Speech engine starting.'; $('start').disabled=true; pending.clear(); seq=[0,0]; baseFrame=undefined;
  for (const child of [...$('transcript').children]) if (!['partial-0','partial-1'].includes(child.id) && child.tagName !== 'STRONG') child.remove();
  $('partial-0').textContent=''; $('partial-1').textContent='';
  try {
    const selected=[];
    if ($('tab').checked) { const s=await navigator.mediaDevices.getDisplayMedia({video:true,audio:true}); streams.push(s); if (!s.getAudioTracks().length) throw new Error('No tab audio was shared. Try again and enable audio in the browser picker.'); selected.push([1,s]); }
    if ($('mic').checked) { const s=await navigator.mediaDevices.getUserMedia({audio:true}); streams.push(s); selected.push([0,s]); }
    selected.sort((a,b)=>a[0]-b[0]);
    context=new AudioContext({sampleRate:16000});
    if(context.sampleRate!==16000) throw new Error('This browser could not create a 16 kHz audio context. Capture has stopped.');
    await context.audioWorklet.addModule('/assets/audio-worklet.js');
    const boot=await (await fetch('/api/bootstrap')).json();
    const scheme=location.protocol==='https:'?'wss:':'ws:';
    socket=new WebSocket(`${scheme}//${location.host}/ws/record`,['verdict.'+boot.token]);
    await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=()=>reject(new Error('Recording service is unavailable.'));});
    socket.send(JSON.stringify({type:'start',proto:1,title:$('title').value,consent:true,sample_rate:16000,channels:selected.map(([c])=>c?'tab':'mic'),speech_engine:$('speech-engine').value,vocabulary:$('vocabulary').value || null,update_seconds:Number($('update-seconds').value)}));
    await new Promise((resolve,reject)=>{socket.onmessage=e=>{const m=JSON.parse(e.data); if(m.type==='ready')resolve();else if(m.type==='error')reject(new Error(m.message));};socket.onclose=()=>reject(new Error('Recording connection closed.'));});
    socket.onmessage=e=>{const m=JSON.parse(e.data);if(m.type==='ack')pending.delete(`${m.channel}:${m.sequence}`);if(m.type==='asr.status')$('asr-status').textContent=m.state==='ready'?'Speech engine ready. Speaker identities are not verified.':`Speech engine ${m.state}: ${m.reason || ''}`;if(m.type==='transcript.partial')$(`partial-${m.channel}`).textContent=`${m.channel===0?'Mic':'Tab'} · ${m.text}`;if(m.type==='transcript.final'){const line=document.createElement('p');line.textContent=`${m.line_id} · ${m.channel===0?'Mic':'Tab'} · ${Math.floor(m.t_start_ms/1000)}s · ${m.text}`;$('transcript').appendChild(line);$(`partial-${m.channel}`).textContent='';}if(m.type==='stopped'){message(`Audio saved. Transcript status: ${m.transcription}. Open the meeting library to generate notes.`);$('connection').textContent='Saved';socket.close();$('start').disabled=false;refreshLibrary();} if(m.type==='error')message(m.message);};
    socket.onclose=()=>{ if(context){closeCapture();$('stop').disabled=true;message(`Connection closed. ${pending.size} frames were not acknowledged; recording is interrupted.`);} else if($('start').disabled && $('connection').textContent==='Recording') {message('Connection closed before finalization was confirmed; check the meeting library.');} $('start').disabled=false; };
    nodes=[];
    for(const [channel,stream] of selected){const source=context.createMediaStreamSource(stream);const node=new AudioWorkletNode(context,'verdict-capture');source.connect(node); node.connect(context.destination); nodes.push(node);node.port.onmessage=({data})=>{if(data.type==='samples'){if(pending.size>=2400){message('Audio queue limit reached. Recording interrupted; some audio may not be saved.');socket.close();return;}if(baseFrame===undefined)baseFrame=data.firstFrame; const ms=Math.max(0,Math.floor((data.firstFrame-baseFrame)/16));const n=seq[channel]++; const frame=encodeFrame(channel,n,ms,data.samples);let rms=0;for(const x of data.samples)rms+=x*x;$(channel?'tab-level':'mic-level').value=Math.min(1,Math.sqrt(rms/data.samples.length)*5);pending.set(`${channel}:${n}`,frame);if(socket.readyState===WebSocket.OPEN)socket.send(frame);}else if(data.type==='flushed' && node._flush)node._flush();};}
    await context.resume();started=performance.now();ticker=setInterval(()=>{const t=Math.floor((performance.now()-started)/1000);$('timer').textContent=`${String(Math.floor(t/60)).padStart(2,'0')}:${String(t%60).padStart(2,'0')}`;},1000);
    $('stop').disabled=false;$('connection').textContent='Recording';message('Recording audio locally.');
  }catch(error){closeCapture();if(socket && socket.readyState===WebSocket.OPEN)socket.close();$('start').disabled=false;message(error.message);}
}
async function stop(){ $('stop').disabled=true;const flushed=Promise.all(nodes.map(node=>new Promise(resolve=>{node._flush=resolve;node.port.postMessage('flush');})));const result=await Promise.race([flushed.then(()=>true),new Promise(resolve=>setTimeout(()=>resolve(false),5000))]);closeCapture();if(!result){socket.close();$('start').disabled=false;message('Capture did not finish flushing. Recording was interrupted; audio may be incomplete.');return;}const deadline=Date.now()+10000;while(pending.size && Date.now()<deadline && socket.readyState===WebSocket.OPEN) await new Promise(r=>setTimeout(r,50));if(pending.size||socket.readyState!==WebSocket.OPEN){message(`${pending.size} audio frames remain unacknowledged. Recording was interrupted.`);$('start').disabled=false;return;}socket.send(JSON.stringify({type:'stop'}));message('Finalizing recording…');}
$('start').addEventListener('click',start);$('stop').addEventListener('click',stop);window.addEventListener('beforeunload',e=>{if(context){e.preventDefault();e.returnValue='';}});
fetch('/api/bootstrap').then(r=>{if(!r.ok)throw Error();$('connection').textContent='Service ready';}).catch(()=>{$('connection').textContent='Service unavailable';$('start').disabled=true;});
refreshLibrary();
