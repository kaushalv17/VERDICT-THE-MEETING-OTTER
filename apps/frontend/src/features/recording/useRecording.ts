import {useEffect,useRef,useState} from 'react';
import {RecordingClient} from './recordingClient';
import {initial,type Settings,type Snapshot} from './recordingTypes';

export function useRecording(onCompleted:(id:string)=>void,onActive:(active:boolean)=>void){
 const [snapshot,setSnapshot]=useState<Snapshot>(initial);const completeRef=useRef(onCompleted);completeRef.current=onCompleted;const activeRef=useRef(onActive);activeRef.current=onActive;
 const client=useRef<RecordingClient|null>(null);if(!client.current)client.current=new RecordingClient(setSnapshot,id=>completeRef.current(id));
 const active=['requesting','connecting','initializing','recording','degraded','stopping','saving'].includes(snapshot.phase);
 useEffect(()=>{activeRef.current(active);const warn=(e:BeforeUnloadEvent)=>{if(active){e.preventDefault();e.returnValue=''}};window.addEventListener('beforeunload',warn);return()=>{window.removeEventListener('beforeunload',warn);activeRef.current(false)}},[active]);
 useEffect(()=>()=>client.current?.dispose(),[]);
 return {snapshot,active,start:(settings:Settings)=>client.current?.start(settings),stop:()=>client.current?.stop(),highlight:()=>client.current?.highlight()};
}
