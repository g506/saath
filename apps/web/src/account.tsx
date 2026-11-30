import React, { useEffect, useState } from 'react';
import { Heart, Leaf, LoaderCircle, ShieldCheck } from 'lucide-react';

type Session = {session_id:string; tokens:Record<string,string>; account?:boolean; user?:{username:string;display_name:string;is_demo:boolean}};
const currentRole = () => location.pathname.startsWith('/parent') ? 'parent' : location.pathname.startsWith('/merchant') ? 'merchant' : location.pathname==='/' && localStorage.getItem('saath-view')==='parent' ? 'parent' : 'family';

export function AccountGate({render}:{render:(session:Session,signOut:()=>Promise<void>)=>React.ReactNode}) {
  const [session,setSession]=useState<Session|null>(null),[loading,setLoading]=useState(true);
  const [register,setRegister]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
  useEffect(()=>{let alive=true;(async()=>{try{
    const hash=new URLSearchParams(location.hash.slice(1));
    if(hash.get('session')&&hash.get('token')){
      const invite={session_id:hash.get('session')!,tokens:{[currentRole()]:hash.get('token')!}};
      sessionStorage.setItem('saath-invite',JSON.stringify(invite));
      history.replaceState(null,'',location.pathname);
      if(alive)setSession(invite);
      return;
    }
    const response=await fetch('/api/auth/me');
    if(response.ok){if(alive)setSession(await response.json());return;}
    if(response.status!==401)throw new Error('Could not reach your account. Please reload and try again.');
    const stored=sessionStorage.getItem('saath-invite');
    if(stored){const invite=JSON.parse(stored);if(invite.tokens[currentRole()]&&alive)setSession(invite);}
  }catch(e){if(alive)setError((e as Error).message);}finally{if(alive)setLoading(false);}})();return()=>{alive=false;};},[]);
  async function authenticate(body:Record<string,string>,creating=false){
    setBusy(true);setError('');
    try{const response=await fetch('/api/auth/'+(creating?'register':'login'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const result=await response.json();
      if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Check the fields and try again.');
      sessionStorage.removeItem('saath-invite');localStorage.removeItem('saath-session');
      setSession(result);
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function signOut(){
    const response=await fetch('/api/auth/logout',{method:'POST',headers:{'Content-Type':'application/json'}});
    if(!response.ok){setError('Could not sign out. Please try again.');return;}
    sessionStorage.removeItem('saath-invite');localStorage.removeItem('saath-session');
    localStorage.removeItem('saath-view');setSession(null);setError('');
  }
  if(loading)return <div className="loading"><Leaf size={40}/><h2>Opening your family space</h2><LoaderCircle className="spin"/></div>;
  if(session)return render(session,signOut);
  return <div className="auth-page"><aside className="auth-story"><a className="brand" href="/"><span className="brand-mark"><Leaf size={25}/></span>saath<span className="brand-hindi">साथ</span></a><div><span className="soft-label"><Heart size={18}/> A LITTLE CLOSER, EVERY DAY</span><h1>A shared space.<br/>A little more reassurance.</h1><p>Keep your parent’s phone check-ins, medicine timings and daily updates together in your own account.</p></div><p className="auth-footnote"><ShieldCheck size={18}/> Your family’s records stay separate from other accounts.</p></aside><main className="auth-main"><section className="auth-card"><p className="eyebrow">WELCOME TO SAATH</p><h1>{register?'Create your family account':'Good to see you.'}</h1><p>{register?'Start with your own care profile. You can add saved medicines after signing up.':'Sign in to continue caring, together.'}</p><div className="task-tabs"><button className={!register?'selected':''} onClick={()=>{setRegister(false);setError('');}}>Sign in</button><button className={register?'selected':''} onClick={()=>{setRegister(true);setError('');}}>Create account</button></div>
    {error&&<p className="alert" role="alert">{error}</p>}
    <form key={String(register)} onSubmit={e=>{e.preventDefault();authenticate(Object.fromEntries(new FormData(e.currentTarget)) as Record<string,string>,register);}}>
      <label>Username<input name="username" autoComplete="username" minLength={register?3:1} maxLength={64} required placeholder="Your username"/></label>
      {register&&<><label>Your name<input name="display_name" autoComplete="name" maxLength={100} required/></label><label>Parent’s name<input name="parent_name" maxLength={100} required/></label></>}
      <label>Password<input name="password" type="password" autoComplete={register?'new-password':'current-password'} minLength={register?10:1} maxLength={256} required placeholder={register?'At least 10 characters':'Your password'}/></label>
      <button disabled={busy} className="auth-submit">{busy?<LoaderCircle className="spin" size={18}/>:register?'Create account':'Sign in'}</button>
    </form><div className="demo-access"><strong>Just exploring?</strong><p>Use the dummy family profile. This shared account contains sample data only.</p><p><code>testuer</code> / <code>tesuser</code></p><button className="secondary" disabled={busy} onClick={()=>authenticate({username:'testuer',password:'tesuser'})}>Sign in to demo</button></div><p className="auth-footnote">Your family, connected.</p></section></main></div>;
}
