// Owner-only library; all transcript and model output is rendered as text.
export function createLibrary() {
  const panel=document.createElement('section'); panel.className='panel library';
  const heading=document.createElement('h2'); heading.textContent='Meeting library';
  const status=document.createElement('p'); status.className='hint';
  const list=document.createElement('div'); const detail=document.createElement('div'); detail.className='library-detail';
  panel.append(heading,status,list,detail); document.querySelector('main').append(panel);
  let token, objectURL, timer, opened;
  async function get(path) { const r=await fetch(path,{headers:{'X-Verdict-Admin':token}}); if(!r.ok) throw Error(`Request failed (${r.status})`); return r; }
  async function post(path, body) { const r=await fetch(path,{method:'POST',headers:{'X-Verdict-Admin':token,...(body ? {'Content-Type':'application/json'} : {})},body:body ? JSON.stringify(body) : undefined}); if(!r.ok) { let message=await r.text(); throw Error(`Request failed (${r.status}): ${message}`); } return r.json(); }
  async function openSession(id) {
    clearTimeout(timer); opened=id; detail.replaceChildren();
    try {
      const path=`/api/sessions/${encodeURIComponent(id)}`; const session=await (await get(path)).json();
      const title=document.createElement('h3'); title.textContent=session.title;
      const state=document.createElement('p'); state.className='hint'; state.textContent=`${session.state}; live transcript coverage: ${session.transcript_coverage}. Channel labels do not identify speakers.`; detail.append(title,state);
      if(session.state==='stopped') for(const channel of session.channels) {
        const play=document.createElement('button'); play.className='secondary'; play.textContent=`Load ${channel===0?'microphone':'tab'} audio`;
        play.onclick=async()=>{play.disabled=true; try {const response=await get(`${path}/audio/${channel}`); const size=Number(response.headers.get('content-length')); if(!size || size>16*1024*1024) throw Error('Playback preview is limited to recordings under 16 MiB.'); if(objectURL) URL.revokeObjectURL(objectURL); objectURL=URL.createObjectURL(await response.blob()); let player=detail.querySelector('audio'); if(!player){player=document.createElement('audio');player.controls=true;detail.append(player);} player.src=objectURL;await player.play();} catch(error){status.textContent=error.message;} finally {play.disabled=false;}}; detail.append(play);
      }
      const notesHeading=document.createElement('h3'); notesHeading.textContent='Meeting notes'; detail.append(notesHeading);
      const notesState=document.createElement('p'); notesState.className='hint'; detail.append(notesState);
      const refineState=document.createElement('p'); refineState.className='hint'; detail.append(refineState);
      function showStates(s) { notesState.textContent=`Notes: ${s.notes.state}${s.notes.error?' — '+s.notes.error:''}. Extracted claims require human review.`; refineState.textContent=`Refinement: ${s.refinement.state}${s.refinement.error?' — '+s.refinement.error:''}`; }
      showStates(session);
      async function poll(){clearTimeout(timer);if(opened!==id)return;try{const s=await (await get(path)).json();showStates(s);if(['queued','processing'].includes(s.notes.state)||['queued','processing'].includes(s.refinement.state))timer=setTimeout(poll,2000);else await openSession(id);}catch(error){notesState.textContent=`Status refresh failed: ${error.message}`;}}
      if(session.state==='stopped') for(const [label,action] of [['Refine transcript or retry','refine'],['Generate or retry notes','notes']]) {const b=document.createElement('button'); b.className='secondary'; b.textContent=label; b.onclick=async()=>{b.disabled=true;try{await post(`${path}/${action}`);await poll();}catch(error){status.textContent=error.message;b.disabled=false;}};detail.append(b);}
      if(session.notes.state==='ready' && session.notes.closure_issues?.length){
        const h=document.createElement('h4'); h.textContent='Closure review'; detail.append(h);
        for(const issue of session.notes.closure_issues){const p=document.createElement('p');p.textContent=`${issue.task}: ${{missing_owner:'owner not established',missing_deadline:'deadline not established',acceptance_unknown:'personal acceptance not established'}[issue.type]}`;detail.append(p);}
      }
      if(session.notes.state==='ready' && session.notes.review_queue?.length){const h=document.createElement('h4');h.textContent='Semantic review queue';detail.append(h);const p=document.createElement('p');p.className='hint';p.textContent='These candidates are ambiguous and are not active decisions or commitments.';detail.append(p);}
      if(session.notes.state==='ready') for(const [kind, label] of [['decision','Decisions'],['action','Assignments'],['ownership_change','Ownership changes'],['proposal','Proposals'],['open_item','Open items'],['question','Open questions'],['next_step','Next steps'],['fact','Other candidates'],['risk','Risks']]) {
        const items=(session.notes.review_queue||[]).filter(c=>c.kind===kind); if(!items.length) continue; const section=document.createElement('h4');section.textContent=label;detail.append(section); for(const claim of items){
        const row=document.createElement('div'); const p=document.createElement('p');
        p.textContent=`${claim.kind} / ${claim.status}: ${claim.text} (review required)`; row.append(p);
        for(const citation of claim.citations || [claim.citation]){
          const line=session.lines.find(item=>item.id===citation.line_id);
          const evidence=document.createElement('button'); evidence.className='secondary';
          evidence.textContent=`${line ? Math.floor(line.start_ms/1000)+'s' : 'Evidence'}: ?${citation.quote}?`;
          evidence.disabled=!line;
          evidence.onclick=async()=>{evidence.disabled=true;try{
            const response=await get(`${path}/audio/${line.channel}`);const size=Number(response.headers.get('content-length'));
            if(!size || size>16*1024*1024) throw Error('Playback preview is limited to recordings under 16 MiB.');
            if(objectURL) URL.revokeObjectURL(objectURL);objectURL=URL.createObjectURL(await response.blob());
            let player=detail.querySelector('audio');if(!player){player=document.createElement('audio');player.controls=true;detail.append(player);}
            player.src=objectURL;player.currentTime=line.start_ms/1000;await player.play();
          }catch(error){status.textContent=error.message;}finally{evidence.disabled=false;}};
          row.append(evidence);
        } detail.append(row);
      }}
      if(session.notes.state==='ready' && !session.notes.claims.length){const p=document.createElement('p');p.textContent='No citation-valid candidates were extracted.';detail.append(p);}
      const h=document.createElement('h3');h.textContent='Transcript';detail.append(h);
      if(session.versions.length){const select=document.createElement('select');select.setAttribute('aria-label','Transcript version');for(const version of session.versions){const option=document.createElement('option');option.value=version.id;option.textContent=`${version.source} · ${version.created_at}`;option.selected=version.id===session.version_id;select.append(option);}select.onchange=async()=>{try{await post(`${path}/transcript/select`,{version_id:select.value});await openSession(id);}catch(error){status.textContent=error.message;}};detail.append(select);}
      if(!session.lines.length){const p=document.createElement('p');p.textContent='No final transcript lines were saved.';detail.append(p);}
      for(const line of session.lines){const row=document.createElement('div');const p=document.createElement('p');p.textContent=`${line.speaker || (line.channel===0?'Mic':'Tab')} · ${Math.floor(line.start_ms/1000)}s · ${line.text}`;row.append(p);
        if(session.state==='stopped'){const edit=document.createElement('button');edit.className='secondary';edit.textContent='Correct text or speaker';edit.onclick=()=>{const text=document.createElement('textarea');text.value=line.text;const speaker=document.createElement('input');speaker.value=line.speaker||'';speaker.placeholder='Speaker label (optional)';const save=document.createElement('button');save.textContent='Save correction';save.onclick=async()=>{save.disabled=true;try{await post(`${path}/transcript`,{line_id:line.id,text:text.value,speaker:speaker.value});await openSession(id);}catch(error){status.textContent=error.message;save.disabled=false;}};row.append(text,speaker,save);edit.remove();};row.append(edit);}detail.append(row);}
      if(['queued','processing'].includes(session.notes.state)||['queued','processing'].includes(session.refinement.state))timer=setTimeout(poll,2000);
    } catch(error){status.textContent=error.message;}
  }
  return async function refresh(){try{token=(await (await fetch('/api/bootstrap')).json()).token;const data=await (await get('/api/sessions')).json();list.replaceChildren();status.textContent=data.sessions.length?'Open a saved meeting to inspect its transcript and audio.':'No saved meetings yet.';for(const s of data.sessions){const button=document.createElement('button');button.className='library-item';button.textContent=`${s.title} · ${s.state}`;button.onclick=()=>openSession(s.id);list.append(button);}}catch{status.textContent='Meeting library is unavailable.';}};
}
