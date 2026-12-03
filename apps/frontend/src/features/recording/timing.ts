/** Browser audio-context correlation. Excludes microphone hardware latency and model timestamp error. */
export function audioPositionLagMs(contextSeconds:number,baseFrame:number,endMs:number):number|null{
 if(!Number.isFinite(contextSeconds)||!Number.isFinite(baseFrame)||!Number.isFinite(endMs)||baseFrame<0||endMs<0)return null;
 const lag=contextSeconds*1000-(baseFrame/16+endMs);
 return lag>=0&&lag<=600000?lag:null;
}
