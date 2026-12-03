export type Engine = 'whisper'|'zipformer';
export type Phase = 'idle'|'requesting'|'connecting'|'initializing'|'recording'|'degraded'|'stopping'|'saving'|'completed'|'interrupted'|'failed';
export type Settings = {title:string; mic:boolean; tab:boolean; deviceId:string; consent:boolean; autoDiarize:boolean; engine:Engine; vocabulary:string; interval:number};
export type TranscriptLine = {id:string;channel:number;start:number;text:string};
export type Snapshot = {phase:Phase; message:string; sessionId:string; engineState:string; engine:string; elapsed:number; levels:[number,number]; lines:TranscriptLine[]; partials:Record<number,string>; pending:number; transcription:string};
export const initial:Snapshot={phase:'idle',message:'',sessionId:'',engineState:'Not started',engine:'',elapsed:0,levels:[0,0],lines:[],partials:{},pending:0,transcription:''};
