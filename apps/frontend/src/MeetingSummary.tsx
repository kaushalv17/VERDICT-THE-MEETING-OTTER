import React, {useEffect, useState} from 'react';
type Summary={revision:number;text:string;review_state:string;source:string;stale:boolean;source_stale:boolean;review_changed:boolean;source_event_ids:string[]};
const sectionNames=new Set(['Meeting purpose and context','Decisions','Responsibilities','Ownership changes','Deadline changes','Outstanding issues','Proposals','Open issues','Next meeting']);
function GeneratedSummary({text}:{text:string}){
 const sections:{title:string;items:string[]}[]=[];let intro='';
 for(const line of text.split('\n')){
  const value=line.trim();if(!value)continue;
  if(sectionNames.has(value)){sections.push({title:value,items:[]});continue}
  if(value.startsWith('- ')&&sections.length)sections[sections.length-1].items.push(value.slice(2));
  else if(!sections.length)intro+=(intro?' ':'')+value;
 }
 return <div className="summary-sections">{intro&&<p className="muted">{intro}</p>}{sections.map(section=><section className="summary-section" key={section.title}><h3>{section.title}</h3><ul>{section.items.map((item,i)=><li key={i}>{item}</li>)}</ul></section>)}</div>
}
export default function MeetingSummary({summary,onSave,onSource}:{summary:Summary|null;onSave:(text:string,approve:boolean,revision:number)=>Promise<void>;onSource:(id:string)=>void}){
 const [text,setText]=useState(''),[busy,setBusy]=useState(false),[editing,setEditing]=useState(false);
 const legacyIdentifiers=summary?.source==='generated' && /\b[a-z]+(?:_[a-z0-9]+)+\b/i.test(summary.text);
 useEffect(()=>setText(summary?.text||''),[summary?.revision,summary?.text]);
 async function save(approve:boolean){if(!summary)return;setBusy(true);try{await onSave(text,approve,summary.revision)}finally{setBusy(false)}}
 return <section className="claim"><div className="claim-meta">Meeting summary - {summary?.review_state||'unavailable'} {summary?.stale&&'- reassessment needed'}</div>{summary?<>{summary.review_changed&&<p className="notice">A source review changed. Reassess this summary before approving it again.</p>}<p className="muted">{summary.source==='generated'?'Generated draft. Review its sources before approval.':'Human-edited summary; check its review status and sources.'}</p>{editing?<><textarea aria-label="Meeting summary" value={text} onChange={e=>setText(e.target.value)} rows={8} style={{width:'100%'}}/><div className="actions"><button className="outline" disabled={busy||summary.source_stale||!text.trim()} onClick={()=>void save(false)}>Save draft</button><button className="outline" disabled={busy||summary.source_stale||!text.trim()} onClick={()=>void save(true)}>Approve summary</button><button className="outline" onClick={()=>setEditing(false)}>Close editor</button></div></>:<>{legacyIdentifiers?<p className="notice">This older summary contains internal references. Generate intelligence again to refresh it.</p>:summary.source==='generated'?<GeneratedSummary text={summary.text}/>:<div style={{whiteSpace:'pre-wrap'}}>{summary.text}</div>}<button className="outline" onClick={()=>setEditing(true)}>Edit summary</button></>}<details className="summary-sources"><summary>Supporting sources ({summary.source_event_ids.length})</summary>{summary.source_event_ids.map((id,i)=><button key={id} className="evidence-link" onClick={()=>onSource(id)}>Source {i+1}</button>)}</details></>:<p>No summary has been generated for this transcript revision.</p>}</section>
}
