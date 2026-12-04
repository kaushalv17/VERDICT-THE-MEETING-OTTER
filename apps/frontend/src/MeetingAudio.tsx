import React, {useEffect, useRef, useState} from 'react';
export type PlaybackRequest = {meetingId:string; channel:number; time:number; sequence:number};
const format=(n:number)=>Number.isFinite(n)?`${Math.floor(n/60)}:${String(Math.floor(n%60)).padStart(2,'0')}`:'--:--';
export default function MeetingAudio({meetingId,channels,request}:{meetingId:string;channels:number[];request:PlaybackRequest|null}){
 const audio=useRef<HTMLAudioElement>(null), pending=useRef<{time:number;play:boolean}|null>(null);
 const [channel,setChannel]=useState(channels[0]),[position,setPosition]=useState(0),[duration,setDuration]=useState(0),[playing,setPlaying]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
 const source=`/api/sessions/${encodeURIComponent(meetingId)}/audio/${channel}`;
 function applyPending(){const element=audio.current, target=pending.current;if(!element||!target||element.readyState<1)return;pending.current=null;element.currentTime=Math.min(Math.max(0,target.time),Number.isFinite(element.duration)?element.duration:target.time);if(target.play)void element.play().catch(()=>setError('Playback could not start. Press play to retry.'))}
 useEffect(()=>{if(!request||request.meetingId!==meetingId||!channels.includes(request.channel))return;pending.current={time:request.time,play:true};if(request.channel!==channel){setLoading(true);setError('');setChannel(request.channel)}else applyPending()},[request,meetingId]);
 useEffect(()=>{const element=audio.current;return()=>{if(element){element.pause();element.removeAttribute('src');element.load()}}},[]);
 const toggle=()=>{const element=audio.current;if(!element)return;if(element.paused)void element.play().catch(()=>setError('Playback could not start. Press play to retry.'));else element.pause()};
 return <div className="meeting-audio" aria-label="Meeting audio player">
  <audio ref={audio} src={source} preload="metadata" onLoadStart={()=>{setLoading(true);setError('')}} onLoadedMetadata={e=>{setDuration(Number.isFinite(e.currentTarget.duration)?e.currentTarget.duration:0);setLoading(false);applyPending()}} onTimeUpdate={e=>setPosition(e.currentTarget.currentTime)} onDurationChange={e=>setDuration(Number.isFinite(e.currentTarget.duration)?e.currentTarget.duration:0)} onPlay={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onError={()=>{setLoading(false);pending.current=null;setError('Audio could not be loaded.')}} />
  <button type="button" className="audio-play" aria-label={playing?'Pause audio':'Play audio'} onClick={toggle}>{playing?'Pause':'Play'}</button><span className="audio-time">{format(position)} / {format(duration)}</span>
  <input type="range" aria-label="Playback position" min="0" max={duration||0} step="0.1" value={Math.min(position,duration||0)} disabled={!duration} onChange={e=>{if(audio.current)audio.current.currentTime=Number(e.target.value);setPosition(Number(e.target.value))}} />
  <label className="audio-volume">Volume <input type="range" aria-label="Volume" min="0" max="1" step="0.05" defaultValue="1" onChange={e=>{if(audio.current)audio.current.volume=Number(e.target.value)}} /></label>
  <select aria-label="Playback speed" defaultValue="1" onChange={e=>{if(audio.current)audio.current.playbackRate=Number(e.target.value)}}><option value="0.75">0.75x</option><option value="1">1x</option><option value="1.25">1.25x</option><option value="1.5">1.5x</option><option value="2">2x</option></select>
  {channels.length>1&&<select aria-label="Audio source" value={channel} onChange={e=>{pending.current=null;audio.current?.pause();setPosition(0);setDuration(0);setChannel(Number(e.target.value))}}>{channels.map(c=><option value={c} key={c}>{c===0?'Microphone':'Shared tab'}</option>)}</select>}
  {loading&&<span role="status" className="audio-message">Loading audio</span>}{error&&<span role="alert" className="audio-message">{error}</span>}
 </div>
}
