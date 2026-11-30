import React, { useCallback, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Check, Leaf, LoaderCircle, LogOut, Mic, Pill, Square, Volume2, X } from 'lucide-react';
import Vapi from '@vapi-ai/web';
import './style.css';
import { AccountGate } from './account';
import { CallCheckins } from './checkin-calls';
import { CareProgress } from './progress';

type Row = Record<string, any>;
type View = 'parent' | 'children';
type Session = {session_id:string; tokens:Record<string,string>; account?:boolean; user?:Row};

function initialView(session:Session):View {
  if (!session.account) return session.tokens.parent ? 'parent' : 'children';
  if (location.pathname.startsWith('/parent')) return 'parent';
  if (location.pathname.startsWith('/family') || location.pathname.startsWith('/merchant')) return 'children';
  return localStorage.getItem('saath-view') === 'parent' ? 'parent' : 'children';
}

function App({session,onSignOut}:{session:Session;onSignOut:()=>Promise<void>}) {
  const [view,setView] = useState<View>(()=>initialView(session));
  const [data,setData] = useState<Row|null>(null);
  const [error,setError] = useState('');
  const [notice,setNotice] = useState('');
  const [busy,setBusy] = useState(false);
  const [voice,setVoice] = useState<Row>({enabled:false});
  const [callState,setCallState] = useState('idle');
  const [spoken,setSpoken] = useState('Tap Talk to Saath to begin.');
  const [transcript,setTranscript] = useState<string[]>([]);
  const [plan,setPlan] = useState<Row|null>(null);
  const doseTimes:Row[]=plan?.config?.medicine_times||[];
  const vapi = useRef<Vapi|null>(null);
  const callGeneration = useRef(0);
  const role = view === 'parent' ? 'parent' : 'family';
  const authorized = !!session.account || !!session.tokens[role];

  const api = useCallback(async(path:string,body?:Row)=>{
    const token = session.account ? undefined : session.tokens[role];
    const response = await fetch('/api'+path, {
      method:body?'POST':'GET',
      headers:{'Content-Type':'application/json','X-Saath-Role':role,...(token?{Authorization:`Bearer ${token}`}:{})},
      ...(body?{body:JSON.stringify(body)}:{})
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail==='string'?result.detail:'Could not complete this action.');
    return result;
  },[role,session]);

  useEffect(()=>{
    localStorage.setItem('saath-view',view);
    if (location.pathname!=='/') history.replaceState(null,'','/');
  },[view]);

  useEffect(()=>{
    if (!authorized) return;
    let active=true;
    const load=()=>api('/context').then(result=>{if(active)setData(result);}).catch(e=>{if(active)setError(e.message);});
    load();
    if (session.account) api('/checkin-calls/plan').then(p=>{if(active)setPlan(p);}).catch(()=>{if(active)setPlan(null);});
    if (view==='parent') {
      api('/voice/config').then(result=>{if(active)setVoice(result);}).catch(e=>{if(active)setError(e.message);});
    }
    const timer=setInterval(load,5000);
    return ()=>{active=false;clearInterval(timer);};
  },[api,authorized,view,session.account]);

  useEffect(()=>()=>{callGeneration.current++;vapi.current?.stop();},[]);

  function switchView(next:View) {
    if (next===view) return;
    callGeneration.current++;vapi.current?.stop();
    window.speechSynthesis?.cancel();
    window.scrollTo(0,0);
    setCallState('idle');setError('');setNotice('');setView(next);
  }

  async function action(path:string,body:Row,message:string) {
    setBusy(true);setError('');
    try {
      const result=await api(path,body);
      setData(await api('/context'));
      setNotice(message);
      return result;
    } catch(e) {setError((e as Error).message);}
    finally {setBusy(false);}
  }

  async function startVoice() {
    setError('');setCallState('connecting');
    const generation=++callGeneration.current;
    try {
      const config=await api('/voice/config');
      if(generation!==callGeneration.current)return;
      setVoice(config);
      if (!config.enabled) throw new Error(config.message||'Voice calling is not configured yet.');
      const client=new Vapi(config.public_key);vapi.current=client;
      client.on('call-start',()=>setCallState('listening'));
      client.on('call-end',()=>setCallState('idle'));
      client.on('speech-start',()=>setCallState('speaking'));
      client.on('speech-end',()=>setCallState('listening'));
      client.on('error',(e:any)=>{setError(e?.error?.message||e?.message||'Allow microphone access in your browser and try again.');setCallState('idle');});
      client.on('message',(m:any)=>{
        if (m.type==='transcript' && m.transcriptType==='final') {
          setTranscript(t=>[...t,`${m.role}: ${m.transcript}`]);
          if (m.role==='assistant') setSpoken(m.transcript);
        }
      });
      const call=await client.start(config.assistant_id,{metadata:{saath_binding_nonce:config.binding_nonce}});
      if(generation!==callGeneration.current){client.stop();return;}
      if (call?.id) await api('/voice/bind',{call_id:call.id});
    } catch(e) {if(generation!==callGeneration.current)return;vapi.current?.stop();setCallState('idle');setError((e as Error).message);}
  }

  function repeat() {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    const utterance=new SpeechSynthesisUtterance(spoken);
    utterance.lang=data?.profile.language==='English'?'en-IN':'hi-IN';
    window.speechSynthesis.speak(utterance);
  }

  const profile=data?.profile;
  return <div className={'single-app mode-'+view}>
    <header className="single-header">
      <div className="brand"><span className="brand-mark"><Leaf size={25}/></span>saath<span className="brand-hindi">साथ</span></div>
      <div className="single-header-actions">
        <button className="signout-control" onClick={()=>{callGeneration.current++;vapi.current?.stop();window.speechSynthesis?.cancel();onSignOut();}} aria-label="Sign out"><LogOut size={17}/><span>Sign out</span></button>
        <div className="view-toggle" role="group" aria-label="App view">
          <button type="button" aria-pressed={view==='parent'} disabled={!session.account&&!session.tokens.parent} onClick={()=>switchView('parent')}>Parent</button>
          <button type="button" aria-pressed={view==='children'} disabled={!session.account&&!session.tokens.family} onClick={()=>switchView('children')}>Children</button>
        </div>
      </div>
    </header>
    <main className="single-main">
      {error&&<div className="alert" role="alert">{error}<button className="icon-button" aria-label="Dismiss error" onClick={()=>setError('')}><X size={16}/></button></div>}
      {notice&&<div className="notice" role="status"><Check size={17}/>{notice}<button className="icon-button" aria-label="Dismiss message" onClick={()=>setNotice('')}><X size={16}/></button></div>}
      {!authorized?<div className="empty"><h1>Please sign in to your account</h1><p>This invitation does not include either app view.</p><button onClick={onSignOut}>Return to sign in</button></div>:!data?<div className="loading"><Leaf size={36}/><h2>Opening your family space</h2>{error?<button onClick={onSignOut}>Return to sign in</button>:<LoaderCircle className="spin"/>}</div>:<>
        <div className="children-view" data-testid="children-view" hidden={view!=='children'}>
          <div className="single-page-title"><p className="eyebrow">A LITTLE CLOSER, EVERY DAY</p><h1>Good to have you here.</h1><p>Set up {profile.name}’s check-ins and see their answers, all in one place.</p>{profile.is_demo&&<span className="demo-label">Dummy demo profile</span>}</div>
          <CareProgress data={data} plan={plan}/>
          {session.account?<CallCheckins onPlanChange={setPlan} medicines={data.medicines} careDetails={<CareDetails profile={{...profile,_hasMedicines:!!data.medicines.length}} busy={busy} action={action}/>}/>:<div className="call-plan-card"><h2>{profile.name}’s latest check-ins</h2><p>Sign in to your own account to configure calls and medicine timings.</p><button onClick={onSignOut}>Sign in</button><ReportedAnswers observations={data.observations||[]}/></div>}
        </div>
        <div className="parent-view" data-testid="parent-view" hidden={view!=='parent'}>
          <div className="single-page-title"><p className="eyebrow">AAPKA APNA SAATH</p><h1>Namaste, {profile.name?.split(' ')[0]||'ji'}.</h1><p>Dawai ho ya apnon se baat — main yahin hoon.</p>{profile.is_demo&&<span className="demo-label">Dummy demo profile</span>}</div>
          <CareProgress data={data} plan={plan} compact/>
          <div className="parent-companion-card">
            <div className={'voice-orb '+(callState!=='idle'?'listening':'')}><Leaf size={52} strokeWidth={1.4}/></div>
            <h2>{callState==='idle'?'Baat karein?':callState==='connecting'?'Connecting…':callState==='speaking'?'Saath is speaking…':'I’m listening…'}</h2>
            <p className="hindi">बातों में भी, देखभाल में भी — साथ।</p>
            <button className="talk-button" disabled={!voice.enabled||callState!=='idle'} onClick={startVoice}><Mic size={24}/>Talk to Saath</button>
            <p className="voice-mode">{voice.enabled?'Live browser voice · microphone required':'Voice calling is not connected yet. Your family can set up phone check-ins in Children view.'}</p>
            <div className="voice-controls"><button className="secondary" onClick={repeat}><Volume2 size={18}/>Repeat latest</button><button className="secondary" disabled={callState==='idle'} onClick={()=>{vapi.current?.stop();setCallState('idle');}}><Square size={16}/>End conversation</button></div>
            <div className="latest-response" aria-live="polite"><span>LATEST RESPONSE</span><p lang={profile.language==='English'?'en':'hi'}>{spoken}</p></div>
            {!!data.medicines.length&&<div className="parent-medicines"><h3>Your saved medicines</h3>{data.medicines.map((m:Row)=>{const times=doseTimes.find((entry:Row)=>entry.medicine_id===m.id)?.times;return <div key={m.id}><Pill size={20}/><span><strong>{m.name} {m.strength}</strong><small>{m.label}{times?.length?' · '+times.join(', '):''}</small></span></div>;})}</div>}
            {!!transcript.length&&<details className="conversation-transcript"><summary>Conversation transcript</summary>{transcript.map((line,i)=><p key={i}>{line}</p>)}</details>}
          </div>
        </div></>}
    </main>
  </div>;
}

function ReportedAnswers({observations}:{observations:Row[]}) {
  return <div className="recorded-answers">{observations.slice(0,10).map(o=><div key={o.id}><span>{o.question?.label||o.kind}</span><strong>{o.answer?.status==='measured'?(o.kind==='bp'?`${o.answer.systolic} / ${o.answer.diastolic} mmHg`:`${o.answer.value} ${o.answer.unit}`):o.answer?.status}</strong></div>)}</div>;
}

createRoot(document.getElementById('root')!).render(<AccountGate render={(session,signOut)=><App session={session} onSignOut={signOut}/>}/>);

function CareDetails({profile,busy,action}:{profile:Row;busy:boolean;action:(path:string,body:Row,message:string)=>Promise<any>}){
 return <details className="care-details" open={!profile._hasMedicines}><summary>Care details & saved medicines</summary><div className="profile-settings"><div className="section-title"><h3>Your care profile</h3><span>Only add an existing prescribed plan</span></div><div className="profile-settings-grid"><form onSubmit={e=>{e.preventDefault();action('/profile',Object.fromEntries(new FormData(e.currentTarget)),'Care profile saved.');}}><label>Parent’s name<input name="name" required maxLength={100} defaultValue={profile.name}/></label><label>Linked family member<input name="family_name" required maxLength={100} defaultValue={profile.family_name}/></label><button disabled={busy}>Save profile</button></form><form onSubmit={async e=>{e.preventDefault();const form=e.currentTarget;const f=new FormData(form);const r=await action('/medicines',{...Object.fromEntries(f),pack_size:1,price:0},'Saved medicine added.');if(r)form.reset();}}><h3>Add a saved medicine</h3><div className="form-grid"><label>Medicine name<input name="name" required maxLength={100}/></label><label>Prescribed strength<input name="strength" placeholder="From the saved prescription" required maxLength={100}/></label></div><label>Familiar spoken label<input name="label" placeholder="e.g. Subah wali dawai" required maxLength={100}/></label><label>Usual dose period<select name="period"><option value="morning">Morning</option><option value="evening">Evening</option></select></label><p className="form-hint">Set exact dose times below. Use the existing prescribed plan; Saath does not recommend treatment changes.</p><button disabled={busy}>Add saved medicine</button></form></div></div></details>;
}
