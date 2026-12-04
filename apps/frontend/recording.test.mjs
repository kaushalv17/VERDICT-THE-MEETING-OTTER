import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const require=createRequire(import.meta.url),ts=require('typescript');
const dir=path.dirname(fileURLToPath(import.meta.url));
const cache=new Map();
function load(name){if(cache.has(name))return cache.get(name).exports;const mod={exports:{}};cache.set(name,mod);const source=fs.readFileSync(path.join(dir,'src/features/recording',`${name}.ts`),'utf8');const js=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2021}}).outputText;new Function('require','module','exports',js)(p=>load(p.replace('./','')),mod,mod.exports);return mod.exports}
const {RecordingClient}=load('recordingClient'),{encodeFrame}=load('framing');
const settings={title:'fixture',mic:true,tab:false,deviceId:'',consent:true,engine:'whisper',vocabulary:'',interval:2};
function environment({deny=false}={}){
 const tracks=[],sockets=[],nodes=[],contexts=[];
 const stream=()=>{const track={stopped:false,handlers:{},stop(){this.stopped=true},addEventListener(type,fn){this.handlers[type]=fn},end(){this.handlers.ended?.()}};tracks.push(track);return {getTracks:()=>[track],getAudioTracks:()=>[track]}};
 Object.defineProperty(globalThis,'navigator',{configurable:true,value:{mediaDevices:{getUserMedia:async()=>{if(deny)throw Error('Permission denied');return stream()},getDisplayMedia:async()=>stream()}}});
 globalThis.location={protocol:'http:',host:'localhost:8000'};globalThis.window={setInterval,clearInterval,setTimeout,clearTimeout};globalThis.fetch=async()=>({ok:true,json:async()=>({token:'test'})});
 class Socket{static OPEN=1;readyState=0;sent=[];listeners={};constructor(){sockets.push(this);queueMicrotask(()=>{this.readyState=1;this.onopen?.()})}addEventListener(type,fn){this.listeners[type]=fn}send(data){this.sent.push(data);if(typeof data==='string'){const m=JSON.parse(data);if(m.type==='start')queueMicrotask(()=>{this.message({type:'ready',session_id:'session',engine:m.speech_engine});this.message({type:'asr.status',state:'ready',engine:m.speech_engine==='whisper'?'whisper-cuda':'zipformer'})});if(m.type==='stop')queueMicrotask(()=>this.message({type:'stopped',session_id:'session',transcription:'finished'}))}else{const v=new DataView(data);queueMicrotask(()=>this.message({type:'ack',channel:v.getUint8(0),sequence:v.getUint32(1,true),durable:true}))}}message(data){this.onmessage?.({data:JSON.stringify(data)})}close(){this.readyState=3;this.onclose?.()}}
 class Context{sampleRate=16000;state='running';audioWorklet={addModule:async()=>{}};destination={};constructor(){contexts.push(this)}createMediaStreamSource(){return {connect(){}}}async resume(){}async close(){this.state='closed'}}
 class Node{port={onmessage:null,postMessage:(message)=>{if(message==='flush')queueMicrotask(()=>this.port.onmessage?.({data:{type:'flushed'}}))}};constructor(){nodes.push(this)}connect(){}disconnect(){this.disconnected=true}}
 globalThis.WebSocket=Socket;globalThis.AudioContext=Context;globalThis.AudioWorkletNode=Node;
 return {sockets,nodes,tracks,contexts};
}
const tick=()=>new Promise(r=>setImmediate(r));
test('frame serializer uses the existing little endian PCM protocol',()=>{const v=new DataView(encodeFrame(1,7,123,new Float32Array([-1,0,1])));assert.equal(v.getUint8(0),1);assert.equal(v.getUint32(1,true),7);assert.equal(v.getUint32(5,true),123);assert.equal(v.getInt16(9,true),-32768);assert.equal(v.getInt16(13,true),32767);assert.throws(()=>encodeFrame(2,0,0,new Float32Array([0]))) });
test('starts once, replaces partials, acknowledges frames, flushes and finalizes',async()=>{const env=environment(),snapshots=[],completed=[];const client=new RecordingClient(s=>snapshots.push(s),id=>completed.push(id));await Promise.all([client.start(settings),client.start(settings)]);assert.equal(env.sockets.length,1);assert.equal(env.nodes.length,1);const socket=env.sockets[0];const start=JSON.parse(socket.sent[0]);assert.equal(start.vocabulary,null);socket.message({type:'transcript.partial',channel:0,text:'first'});socket.message({type:'transcript.partial',channel:0,text:'replacement'});assert.equal(snapshots.at(-1).partials[0],'replacement');socket.message({type:'transcript.final',channel:0,line_id:'L1',t_start_ms:100,text:'final'});assert.equal(snapshots.at(-1).partials[0],'');assert.equal(snapshots.at(-1).lines[0].text,'final');env.nodes[0].port.onmessage({data:{type:'samples',firstFrame:0,samples:new Float32Array([0.1,0.2])}});await tick();assert.equal(snapshots.at(-1).pending,0);await Promise.all([client.stop(),client.stop()]);await tick();assert.deepEqual(completed,['session']);assert.equal(socket.sent.filter(s=>typeof s==='string'&&JSON.parse(s).type==='stop').length,1);assert.equal(snapshots.at(-1).phase,'completed');assert.equal(env.tracks[0].stopped,true);assert.equal(env.contexts[0].state,'closed');client.dispose()});
test('permission denial fails without creating a connection',async()=>{const env=environment({deny:true}),snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});await client.start(settings);assert.equal(env.sockets.length,0);assert.equal(snapshots.at(-1).phase,'failed');assert.match(snapshots.at(-1).message,/Permission denied/);client.dispose()});
test('unexpected disconnect preserves interrupted state and releases capture',async()=>{const env=environment(),snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});await client.start(settings);env.sockets[0].close();await tick();assert.equal(snapshots.at(-1).phase,'interrupted');assert.equal(snapshots.at(-1).sessionId,'session');assert.equal(env.tracks[0].stopped,true);assert.equal(env.contexts[0].state,'closed');client.dispose()});
test('speech engine failure keeps audio recording and reports degradation',async()=>{const env=environment(),snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});await client.start(settings);env.sockets[0].message({type:'asr.status',state:'unavailable',reason:'admission denied'});assert.equal(snapshots.at(-1).phase,'degraded');assert.equal(snapshots.at(-1).engine,'');assert.match(snapshots.at(-1).message,/admission denied/);env.sockets[0].message({type:'asr.status',state:'ready'});assert.equal(snapshots.at(-1).phase,'degraded');await client.stop();client.dispose()});

test('recognition choices reach the server and the confirmed engine is displayed in state',async()=>{
 for(const engine of ['whisper','zipformer']) {
  const env=environment(), snapshots=[]; const client=new RecordingClient(s=>snapshots.push(s),()=>{});
  await client.start({...settings,engine,vocabulary:'  Acme, Priya  ',interval:1.25});
  const start=JSON.parse(env.sockets[0].sent[0]);
  assert.equal(start.speech_engine,engine); assert.equal(start.vocabulary,'Acme, Priya');
  assert.equal(start.update_seconds,engine==='whisper'?1.25:2); assert.equal(snapshots.at(-1).engine,engine==='whisper'?'whisper-cuda':'zipformer');
  await client.stop(); client.dispose();
 }
});
test('recognition preferences persist and reject invalid stored values',()=>{
 const data=new Map(); globalThis.localStorage={getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
 const {loadRecognitionSettings,saveRecognitionSettings,validInterval}=load('recordingSettings');
 saveRecognitionSettings({engine:'whisper',vocabulary:'Acme',interval:1.25});
 assert.deepEqual(loadRecognitionSettings(),{engine:'whisper',vocabulary:'Acme',interval:1.25});
 saveRecognitionSettings({engine:'zipformer',vocabulary:'Priya',interval:NaN});
 assert.deepEqual(loadRecognitionSettings(),{engine:'zipformer',vocabulary:'Priya',interval:1.25});
 assert.equal(validInterval(0.5),true); assert.equal(validInterval(8),true); assert.equal(validInterval(NaN),false); assert.equal(validInterval(8.1),false);
});

test('audio clock lag correlation rejects mismatched or invalid positions',()=>{
 const {audioPositionLagMs}=load('timing');
 assert.equal(audioPositionLagMs(3,16000,1000),1000);
 assert.equal(audioPositionLagMs(1,16000,100),null);
 assert.equal(audioPositionLagMs(NaN,0,0),null);
});
test('combined capture keeps channel sequence and shared clock independent',async()=>{
 const env=environment(),snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});
 await client.start({...settings,mic:true,tab:true});assert.equal(env.nodes.length,2);
 assert.deepEqual(JSON.parse(env.sockets[0].sent[0]).channels,['mic','tab']);
 env.nodes[0].port.onmessage({data:{type:'samples',firstFrame:16000,samples:new Float32Array([.2])}});
 env.nodes[1].port.onmessage({data:{type:'samples',firstFrame:17600,samples:new Float32Array([.3])}});
 await tick();const frames=env.sockets[0].sent.filter(x=>typeof x!=='string').map(x=>new DataView(x));
 assert.deepEqual(frames.map(v=>[v.getUint8(0),v.getUint32(1,true),v.getUint32(5,true)]),[[0,0,0],[1,0,100]]);
 assert.equal(snapshots.at(-1).pending,0);await client.stop();assert.ok(env.tracks.every(t=>t.stopped));client.dispose();
});
test('shared-tab track termination interrupts and releases all sources',async()=>{
 const env=environment(),snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});
 await client.start({...settings,mic:true,tab:true});env.tracks[0].end();await tick();
 assert.equal(snapshots.at(-1).phase,'interrupted');assert.ok(env.tracks.every(t=>t.stopped));assert.equal(env.contexts[0].state,'closed');client.dispose();
});
test('tab-only capture declares tab channel',async()=>{
 const env=environment();const client=new RecordingClient(()=>{},()=>{});await client.start({...settings,mic:false,tab:true});
 assert.deepEqual(JSON.parse(env.sockets[0].sent[0]).channels,['tab']);
 env.nodes[0].port.onmessage({data:{type:'samples',firstFrame:0,samples:new Float32Array([0])}});await tick();
 assert.equal(new DataView(env.sockets[0].sent.find(x=>typeof x!=='string')).getUint8(0),1);await client.stop();client.dispose();
});

test('records the first browser receipt sample even without a correlated audio position',async()=>{
 const env=environment();const client=new RecordingClient(()=>{},()=>{});
 globalThis.requestAnimationFrame=fn=>{fn();return 1};
 await client.start(settings);
 const socket=env.sockets[0];socket.message({type:'transcript.final',channel:0,text:'spoken',t_end_ms:100});
 const metrics=socket.sent.filter(x=>typeof x==='string').map(x=>JSON.parse(x)).filter(x=>x.type==='telemetry');
 assert.ok(metrics.some(x=>x.metric==='browser_receive_to_paint_opportunity_ms'));
 assert.ok(!metrics.some(x=>x.metric==='audio_position_to_paint_opportunity_ms'));
 await client.stop();client.dispose();delete globalThis.requestAnimationFrame;
});

test('explicit fallback and spoken language settings reach recording service',async()=>{
 const env=environment();const snapshots=[];const client=new RecordingClient(s=>snapshots.push(s),()=>{});
 await client.start({...settings,engine:'whisper',cpuFallback:true,language:'hi'});
 const socket=env.sockets[0];const start=JSON.parse(socket.sent[0]);
 assert.equal(start.cpu_fallback,true);assert.equal(start.language,'hi');
 socket.message({type:'asr.language',channel:0,language:'hi'});
 assert.equal(snapshots.at(-1).detectedLanguages[0],'hi');
 await client.stop();client.dispose();
});
