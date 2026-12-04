import React, {useEffect, useRef, useState} from 'react';
import './landing.css';

const lines = [
  {speaker:'Aman', time:'00:03', text:'We have decided to use PostgreSQL as our primary database.'},
  {speaker:'Priya', time:'00:08', text:'I can complete the API integration by Friday.'},
  {speaker:'Karan', time:'00:13', text:'Could we move the deadline to Monday so we have enough time for testing?'},
  {speaker:'Priya', time:'00:20', text:'Agreed. I will deliver the integration by Monday.'},
];
const words = lines.map(line => line.text.split(' '));
const total = words.reduce((n, line) => n + line.length, 0);

function Demo(){
  const root = useRef<HTMLElement>(null), transcript = useRef<HTMLDivElement>(null);
  const [visible,setVisible] = useState(false), [hidden,setHidden] = useState(document.hidden);
  const [reduced,setReduced] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [count,setCount] = useState(0), [paused,setPaused] = useState(false);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), {threshold:0.15});
    if(root.current) observer.observe(root.current);
    const visibility = () => setHidden(document.hidden);
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const motion = () => setReduced(media.matches);
    document.addEventListener('visibilitychange',visibility); media.addEventListener('change',motion);
    return () => {observer.disconnect(); document.removeEventListener('visibilitychange',visibility); media.removeEventListener('change',motion)};
  },[]);
  useEffect(() => {
    if(!visible || hidden || paused || reduced || count >= total + 5) return;
    const timer = window.setTimeout(() => setCount(c => c + 1), 330);
    return () => window.clearTimeout(timer);
  },[visible,hidden,paused,reduced,count]);
  useEffect(() => {if(transcript.current && !reduced) transcript.current.scrollTop = transcript.current.scrollHeight},[count,reduced]);
  const progress = reduced ? total + 5 : count;
  let remaining = progress;
  const shown = words.map(w => {const n = Math.max(0,Math.min(w.length,remaining)); remaining -= w.length; return n});
  const active = progress < total ? shown.findIndex((n,i) => n < words[i].length) : -1;
  const finished = progress >= total + 4;
  const seconds = Math.floor(Math.min(progress,total) * .33);
  return <section className="demo-section" id="how-it-works" ref={root}>
    <div className="section-heading"><span className="land-eyebrow">A LITTLE LESS TO REMEMBER</span><h2>Be present.<br/>We'll remember the details.</h2><p>See how a conversation becomes something you can act on.</p></div>
    <div className="demo-stage"><div className="demo-inner">
      <div className="participants">{['Aman','Priya','Karan'].map((name,i)=><div className={'participant participant-'+i+(active >= 0 && lines[active].speaker === name ? ' speaking'+(!paused && visible && !hidden && !reduced ? ' animating':''):'')} key={name}><div className="participant-photo"/><span className="participant-name">{name}</span>{active >= 0 && lines[active].speaker === name && <span className="speaker-indicator" aria-label="Speaking"><i/><i/><i/></span>}</div>)}</div>
      <div className="demo-doc"><div className="doc-top"><div><span className="land-eyebrow">MEETING NOTES</span><h3>Product launch sync</h3><p>Today · 3 participants</p></div><span className="live-badge">{finished?'Notes ready':'Illustrative transcript'}</span></div>
        <div className="demo-transcript" ref={transcript} aria-label="Illustrative transcript">{lines.map((line,i)=>shown[i]>0&&<div className="demo-line" key={i}><span className={'line-initial initial-'+i}>{line.speaker[0]}</span><div><div><strong>{line.speaker}</strong><time>{line.time}</time></div><p>{words[i].slice(0,shown[i]).join(' ')}</p></div></div>)}</div>
      </div>
      <div className="demo-controls"><button type="button" onClick={()=>setPaused(!paused)} disabled={reduced || finished} aria-label={paused?'Resume demonstration':'Pause demonstration'}>{paused?'▶':'Ⅱ'}</button><span className="record-dot"/><span className="control-label">Illustrative recording</span><div className={'waveform '+(!paused && visible && !hidden && !reduced && !finished?'moving':'')} aria-hidden="true">{Array.from({length:32},(_,i)=><i key={i} style={{height:`${5+(i*13%17)}px`}}/>)}</div><time>{String(Math.floor(seconds/60)).padStart(2,'0')}:{String(seconds%60).padStart(2,'0')}</time><button type="button" onClick={()=>{setCount(0);setPaused(false)}} disabled={reduced} aria-label="Replay demonstration">↻</button></div>
      {finished&&<div className="demo-result"><span className="land-eyebrow">MEETING INTELLIGENCE</span><h3>Here's what was agreed.</h3><div className="result-grid"><div><b>Decision</b><p>Adopt PostgreSQL as the primary database.</p></div><div><b>Commitment</b><p>Complete API integration.</p></div><div><b>Owner</b><p>Priya</p></div><div><b>Current deadline</b><p>Monday <span className="old-deadline">Previously Friday</span></p></div></div><div className="result-evidence"><b>Evidence</b><p>“We have decided to use PostgreSQL as our primary database.” — Aman, 00:03</p><p>“I can complete the API integration by Friday.” / “Agreed. I will deliver the integration by Monday.” — Priya, 00:08 &amp; 00:20</p></div></div>}
    </div></div><p className="demo-caption">Illustrative product demonstration · Scripted conversation, not live inference</p>
  </section>
}

export default function Landing({open}:{open:(record:boolean)=>void}){
 return <div className="landing"><div className="top-edge"/><nav className="land-nav" aria-label="Landing navigation"><a className="land-brand" href="#top">verdict.</a><div className="land-links"><a href="#product">Product</a><a href="#how-it-works">How it works</a><a href="#features">Features</a><a href="#privacy">Privacy</a></div><button onClick={()=>open(false)}>Open workspace</button></nav>
 <main id="top"><header className="land-hero" id="product"><span className="hero-pill"><i/>Your meetings, truly remembered</span><h1>Meetings end.<br/>Accountability <em>shouldn't.</em></h1><p>Turn conversations into decisions, commitments and knowledge<br className="desktop-break"/> that never get lost. All on your device.</p><button className="land-primary" onClick={()=>open(true)}>Start a meeting</button><small>No meeting bot. No cloud required.</small></header>
 <Demo/>
 <div id="features" className="stories"><section className="story"><div className="story-copy"><span className="land-eyebrow">EVIDENCE ENGINE</span><h2>Every decision<br/>has a source.</h2><p>Go back to the words behind a decision. Inspect the transcript and listen to the relevant moment before you approve a record.</p></div><div className="story-art sage"><div className="mini-window"><span className="mini-label">DECISION · REVIEWED</span><h3>Adopt PostgreSQL as the primary database.</h3><div className="mini-rule"/><span className="mini-label">SOURCE CONVERSATION · 00:03</span><blockquote>“We have decided to use PostgreSQL as our primary database.”</blockquote><span className="mini-chip">Aman · Transcript evidence</span></div></div></section>
 <section className="story reverse"><div className="story-copy"><span className="land-eyebrow">COMMITMENT INTELLIGENCE</span><h2>Keep promises from becoming forgotten notes.</h2><p>Review who owns what, and keep the history when a deadline or owner changes. The conversation stays close at hand.</p></div><div className="story-art lavender"><div className="mini-window"><span className="mini-label">COMMITMENT</span><h3>Complete API integration</h3><div className="mini-rule"/><div className="mini-row"><span>Owner</span><b>Priya</b></div><div className="mini-row"><span>Current deadline</span><b>Monday</b></div><div className="mini-row"><span>Previous deadline</span><b className="muted-value">Friday</b></div></div></div></section>
 <section className="story"><div className="story-copy"><span className="land-eyebrow">CLOSURE AUDIT</span><h2>Know what is still unresolved.</h2><p>Bring gaps into view, from missing deadlines to uncertain acceptance. Review the source before deciding what needs attention.</p></div><div className="story-art cream"><div className="mini-window"><span className="mini-label">CLOSURE AUDIT</span><h3>Needs your attention</h3><div className="audit-item"><span>!</span><div><b>Deadline not specified</b><p>Confirm when this commitment is due.</p></div></div><div className="audit-item"><span>?</span><div><b>Acceptance unknown</b><p>Check whether the owner accepted.</p></div></div></div></div></section>
 <section className="story reverse"><div className="story-copy"><span className="land-eyebrow">ORGANIZATIONAL MEMORY</span><h2>A memory for every meeting.</h2><p>Search past conversations and reviewed records, then follow the evidence back to its meeting. Ask Verdict helps you find relevant historical sources.</p></div><div className="story-art pearl"><div className="mini-window"><span className="mini-label">HISTORICAL SOURCES</span><h3>What did we decide about the database?</h3><div className="mini-rule"/><p>Adopt PostgreSQL as the primary database.</p><span className="mini-chip">Product launch sync · Decision</span><p className="mini-note">Illustrative search result</p></div></div></section>
 <section className="story" id="privacy"><div className="story-copy"><span className="land-eyebrow">PRIVATE BY DESIGN</span><h2>Your conversations stay yours.</h2><p>Recordings and meeting data stay on your device. Speech and intelligence can run locally with the configured models, and sharing is limited to a separate, scoped read-only snapshot you choose to create.</p><p className="story-note">Local processing depends on model availability and resource admission. Always review generated records.</p></div><div className="privacy-art"><div className="privacy-ring"><span>verdict.</span><small>YOUR DEVICE</small></div><p>Local conversations.<br/>Your choice to share.</p></div></section></div>
 <section className="land-closing"><span className="land-eyebrow">A LITTLE MORE CLARITY</span><h2>Make every conversation count.</h2><p>Start with a conversation. Leave with clarity.</p><button className="land-primary" onClick={()=>open(false)}>Open VERDICT</button></section></main><footer className="land-footer"><a className="land-brand" href="#top">verdict.</a><span>Meeting memory, with evidence.</span><a href="#privacy">Privacy</a><a href="#top">Back to top</a></footer></div>
}

