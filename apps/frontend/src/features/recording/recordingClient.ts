import {encodeFrame} from './framing';
import {audioPositionLagMs} from './timing';
import {initial, type Settings, type Snapshot, type Phase} from './recordingTypes';

type EventMessage = {type:string; session_id?:string; channel?:number; sequence?:number; state?:string; engine?:string; reason?:string; text?:string; line_id?:string; t_start_ms?:number; t_end_ms?:number; transcription?:string; message?:string; language?:string; speaker?:string};
const wait=(ms:number)=>new Promise<void>(resolve=>setTimeout(resolve,ms));
export class RecordingClient {
 private snapshot:Snapshot={...initial}; private socket:WebSocket|null=null; private context:AudioContext|null=null; private streams:MediaStream[]=[]; private nodes:AudioWorkletNode[]=[]; private pending=new Set<string>(); private seq=[0,0]; private sentAt=new Map<string,number>(); private lastDisplaySample:Record<string,number>={}; private baseFrame:number|undefined; private timer:number|undefined; private finalTimer:number|undefined; private started=0; private locked=false; private disposed=false; private coverageDegraded=false; private expectedClose=false; private readyResolve:(()=>void)|null=null; private readyReject:((e:Error)=>void)|null=null; private flushers=new Map<AudioWorkletNode,()=>void>();
 constructor(private update:(snapshot:Snapshot)=>void,private completed:(id:string)=>void){}
 private emit(patch:Partial<Snapshot>){this.snapshot={...this.snapshot,...patch};if(!this.disposed)this.update(this.snapshot)}
 private phase(phase:Phase,message=''){this.emit({phase,message})}
 async start(settings:Settings){
  if(this.locked||this.disposed)return; this.locked=true; this.expectedClose=false; this.coverageDegraded=false; this.pending.clear();this.sentAt.clear();this.lastDisplaySample={};this.seq=[0,0];this.baseFrame=undefined;this.snapshot={...initial};this.phase('requesting','Requesting audio permissions.');
  try{
   if(settings.engine==='deepgram'&&!settings.cloudConsent)throw new Error('Authorize Deepgram cloud transcription first.');
   if(!settings.consent||(!settings.mic&&!settings.tab))throw new Error('Choose an audio source and confirm participant consent.');
   const selected:Array<[number,MediaStream]>=[];
   if(settings.tab){const stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:true});this.streams.push(stream);if(this.disposed)throw new Error('Recording was closed.');if(!stream.getAudioTracks().length)throw new Error('No shared-tab audio was supplied. Select a tab and enable audio in the browser picker.');selected.push([1,stream])}
   if(settings.mic){const stream=await navigator.mediaDevices.getUserMedia({audio:settings.deviceId?{deviceId:{exact:settings.deviceId}}:true});this.streams.push(stream);if(this.disposed)throw new Error('Recording was closed.');selected.push([0,stream])}
   if(this.disposed)throw new Error('Recording was closed.');
   selected.sort((a,b)=>a[0]-b[0]);
   for(const [channel,stream] of selected)for(const track of (channel===1?stream.getTracks():stream.getAudioTracks()))track.addEventListener('ended',()=>{if(!this.expectedClose)this.interrupt('An audio source ended. The recording was interrupted; acknowledged audio remains available.')},{once:true});
   this.context=new AudioContext({sampleRate:16000});if(this.context.sampleRate!==16000)throw new Error('The browser could not create a 16 kHz audio context.');
   await this.context.audioWorklet.addModule('/assets/audio-worklet.js');
   if(this.disposed)throw new Error('Recording was closed.');
   this.phase('connecting','Connecting to the local recording service.');
   const response=await fetch('/api/bootstrap');if(!response.ok)throw new Error('Recording service is unavailable.');const boot=await response.json();
   if(this.disposed)throw new Error('Recording was closed.');
   const socket=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/ws/record`,['verdict.'+boot.token]);this.socket=socket;
   const ready=new Promise<void>((resolve,reject)=>{this.readyResolve=resolve;this.readyReject=reject});void ready.catch(()=>{});
   socket.onmessage=e=>{const received=performance.now();try{this.handle(JSON.parse(e.data) as EventMessage,received)}catch{this.interrupt('Invalid response from the recording service.')}};
   socket.onclose=()=>{this.readyReject?.(new Error('Recording connection closed.'));this.readyReject=null;if(!this.expectedClose&&!this.disposed)this.interrupt(`Connection lost. ${this.pending.size} frames were not acknowledged. Inspect the interrupted meeting.`)};
   socket.onerror=()=>this.readyReject?.(new Error('Recording service is unavailable.'));
   await new Promise<void>((resolve,reject)=>{socket.onopen=()=>resolve();socket.addEventListener('error',()=>reject(new Error('Recording service is unavailable.')),{once:true});socket.addEventListener('close',()=>reject(new Error('Recording connection closed.')),{once:true})});
   socket.send(JSON.stringify({type:'start',proto:1,title:settings.title.trim()||'Untitled meeting',consent:true,sample_rate:16000,channels:selected.map(([c])=>c?'tab':'mic'),meeting_url:settings.meetingUrl||null,operator_admitted:settings.operatorAdmitted??false,participant_notice:settings.participantNotice??false,speech_engine:settings.engine||null,cloud_consent:settings.cloudConsent===true,cpu_fallback:settings.cpuFallback??false,language:settings.engine==='zipformer'?'en':settings.language||'en',auto_diarize:settings.autoDiarize??false,vocabulary:settings.vocabulary.trim()||null,update_seconds:settings.engine==='whisper'?settings.interval:2}));
   await ready;
   if(this.disposed||!this.context||socket.readyState!==WebSocket.OPEN)throw new Error('Recording connection closed.');
   for(const [channel,stream] of selected){const source=this.context.createMediaStreamSource(stream);const node=new AudioWorkletNode(this.context,'verdict-capture');source.connect(node);node.connect(this.context.destination);this.nodes.push(node);node.port.onmessage=({data})=>{if(data.type==='flushed'){this.flushers.get(node)?.();this.flushers.delete(node);return}if(data.type!=='samples')return;const samples=data.samples as Float32Array;if(this.pending.size>=2400){this.interrupt('Audio queue limit reached. Some audio may not have been saved.');return}if(this.baseFrame===undefined)this.baseFrame=data.firstFrame;const ms=Math.max(0,Math.floor((data.firstFrame-this.baseFrame!)/16));const sequence=this.seq[channel]++;const frame=encodeFrame(channel,sequence,ms,samples);let rms=0;for(const x of samples)rms+=x*x;const levels:[number,number]=[...this.snapshot.levels];levels[channel]=Math.min(1,Math.sqrt(rms/samples.length)*5);this.pending.add(`${channel}:${sequence}`);if(sequence%20===0)this.sentAt.set(`${channel}:${sequence}`,performance.now());if(socket.readyState!==WebSocket.OPEN){this.interrupt('Connection lost while sending audio.');return}socket.send(frame);this.emit({levels,pending:this.pending.size})}}
   await this.context.resume();this.started=performance.now();this.timer=window.setInterval(()=>this.emit({elapsed:Math.floor((performance.now()-this.started)/1000)}),1000);
   if(this.snapshot.engineState==='unavailable'||this.snapshot.engineState==='degraded')this.phase('degraded','Audio is recording; transcription is unavailable or incomplete.');else if(this.snapshot.engineState==='ready')this.phase('recording','Audio is recording locally.');else this.phase('initializing','Audio is recording; speech recognition is starting.');
  }catch(error){const message=error instanceof Error?error.message:String(error);const hasSession=!!this.snapshot.sessionId;this.expectedClose=true;this.socket?.close();await this.cleanup();this.locked=false;if(!this.disposed)this.phase(hasSession?'interrupted':'failed',message)}
 }
 private handle(m:EventMessage,received:number){
  if(m.type==='ready'){this.emit({sessionId:m.session_id||'',engine:''});this.readyResolve?.();this.readyResolve=null;this.readyReject=null}
  else if(m.type==='asr.language'&&m.channel!==undefined&&m.language){this.emit({detectedLanguages:{...this.snapshot.detectedLanguages,[m.channel]:m.language}})}
  else if(m.type==='highlight.status'){this.emit({message:m.state==='saved'?'Highlight saved.':m.reason||'Highlight could not be saved.'})}
  else if(m.type==='ack'){const key=`${m.channel}:${m.sequence}`;this.pending.delete(key);const sent=this.sentAt.get(key);if(sent!==undefined){this.sentAt.delete(key);this.metric('ack_round_trip_ms',performance.now()-sent)}this.emit({pending:this.pending.size})}
  else if(m.type==='asr.status'){const state=m.state||'unknown';this.emit({engineState:state,recognitionNote:m.reason||'',...(state==='ready'?{engine:m.engine||''}:state==='unavailable'?{engine:''}:{})});if(state==='ready'&&!this.coverageDegraded&&['initializing','degraded'].includes(this.snapshot.phase))this.phase('recording','Audio is recording locally.');if(['unavailable','degraded','failed'].includes(state)){this.coverageDegraded=true;if(['initializing','recording','degraded'].includes(this.snapshot.phase))this.phase('degraded',`Audio is recording; transcription ${state}. ${m.reason||''}`)} }
  else if(m.type==='transcript.partial'&&m.channel!==undefined){this.emit({partials:{...this.snapshot.partials,[m.channel]:m.text||''}});this.displayTiming(m,received)}
  else if(m.type==='transcript.final'&&m.channel!==undefined){const line={id:m.line_id||`${m.channel}-${m.t_start_ms}`,channel:m.channel,start:m.t_start_ms||0,text:m.text||'',speaker:m.speaker};this.emit({lines:[...this.snapshot.lines.filter(l=>l.id!==line.id),line],partials:{...this.snapshot.partials,[m.channel]:''}});this.displayTiming(m,received)}
  else if(m.type==='stopped'){this.expectedClose=true;this.socket?.close();this.emit({transcription:m.transcription||'unknown'});this.phase('completed',`Audio saved. Transcript coverage: ${m.transcription||'unknown'}.`);this.locked=false;void this.cleanup();if(m.session_id&&!this.disposed)this.completed(m.session_id)}
  else if(m.type==='error'){const error=new Error(m.message||'Recording failed.');if(this.readyReject){this.readyReject(error);this.readyReject=null}else this.interrupt(error.message)}
 }
 private metric(metric:string,value:number){if(Number.isFinite(value)&&value>=0&&value<=600000&&this.socket?.readyState===WebSocket.OPEN)this.socket.send(JSON.stringify({type:'telemetry',metric,value}))}
 private displayTiming(m:EventMessage,received:number){const context=this.context,base=this.baseFrame,end=m.t_end_ms,last=this.lastDisplaySample[m.type];if(end===undefined||!m.text||typeof requestAnimationFrame!=='function'||(last!==undefined&&received-last<1000))return;this.lastDisplaySample[m.type]=received;requestAnimationFrame(()=>{this.metric('browser_receive_to_paint_opportunity_ms',performance.now()-received);if(!context||base===undefined||this.context!==context||context.state==='closed')return;const lag=audioPositionLagMs(context.currentTime,base,end);if(lag!==null){this.metric('audio_position_to_paint_opportunity_ms',lag);this.metric(m.type==='transcript.final'?'final_audio_position_to_paint_ms':'partial_audio_position_to_paint_ms',lag)}})}
 highlight(){if(!this.context||this.baseFrame===undefined||this.socket?.readyState!==WebSocket.OPEN||!['initializing','recording','degraded'].includes(this.snapshot.phase))return;const capture_ms=Math.max(0,Math.floor((this.context.currentTime-this.baseFrame/16000)*1000));this.socket.send(JSON.stringify({type:'highlight',capture_ms}))}
 async stop(){
  if(!['initializing','recording','degraded'].includes(this.snapshot.phase)||!this.socket)return;
  this.phase('stopping','Flushing captured audio.');
  const flushed=Promise.all(this.nodes.map(node=>new Promise<void>(resolve=>{this.flushers.set(node,resolve);node.port.postMessage('flush')})));
  const ok=await Promise.race([flushed.then(()=>true),wait(5000).then(()=>false)]);await this.cleanupCapture();
  if(!ok){this.interrupt('Audio flush timed out. The meeting is interrupted and audio may be incomplete.');return}
  const deadline=Date.now()+10000;while(this.pending.size&&Date.now()<deadline&&this.socket?.readyState===WebSocket.OPEN)await wait(50);
  if(this.pending.size||this.socket?.readyState!==WebSocket.OPEN){this.interrupt(`${this.pending.size} audio frames were not acknowledged. The meeting is interrupted.`);return}
  this.phase('saving','Audio acknowledged. Waiting for transcript finalization and save confirmation.');this.socket.send(JSON.stringify({type:'stop'}));
  this.finalTimer=window.setTimeout(()=>{if(this.snapshot.phase==='saving')this.interrupt('Save confirmation timed out. Check the meeting before trying recovery.')},35000);
 }
 private interrupt(message:string){if(this.disposed||['completed','interrupted','failed'].includes(this.snapshot.phase))return;this.expectedClose=true;this.socket?.close();void this.cleanup();this.locked=false;this.phase(this.snapshot.sessionId?'interrupted':'failed',message)}
 private async cleanupCapture(){if(this.timer!==undefined)clearInterval(this.timer);this.timer=undefined;for(const n of this.nodes){n.port.onmessage=null;n.disconnect()}this.nodes=[];for(const s of this.streams)for(const t of s.getTracks())t.stop();this.streams=[];const context=this.context;this.context=null;if(context&&context.state!=='closed')await context.close().catch(()=>{});this.emit({levels:[0,0]})}
 private async cleanup(){if(this.finalTimer!==undefined)clearTimeout(this.finalTimer);this.finalTimer=undefined;await this.cleanupCapture();this.flushers.clear()}
 dispose(){this.disposed=true;this.expectedClose=true;this.socket?.close();void this.cleanup()}
}
