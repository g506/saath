import {useEffect, useRef, useState} from 'react';
import {Pause, Phone, Play, RotateCcw, Square} from 'lucide-react';
import script from './demo-script.json';

export function DemoCall({active}:{active:boolean}) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playing,setPlaying] = useState(false);
  const [started,setStarted] = useState(false);
  const [ended,setEnded] = useState(false);
  const [position,setPosition] = useState(0);
  const [error,setError] = useState('');
  const turn = script.filter(line=>line.start<=position).at(-1) || script[0];

  function reset() {
    if (audio.current) {audio.current.pause();audio.current.currentTime=0;}
    setPlaying(false);setStarted(false);setEnded(false);setPosition(0);setError('');
  }
  useEffect(()=>{if(!active)reset();},[active]);
  useEffect(()=>{const player=audio.current;return()=>{player?.pause();};},[]);

  async function play() {
    if (!audio.current) return;
    setError('');
    if (ended) audio.current.currentTime=0;
    try {await audio.current.play();}
    catch(e) {if ((e as Error).name!=='AbortError')setError('Audio could not play. Please try again.');}
  }

  return <div className="demo-call">
    <audio ref={audio} src="/audio/parent-demo-hi.mp3" preload="none"
      onPlay={()=>{setPlaying(true);setStarted(true);setEnded(false);}}
      onPause={()=>setPlaying(false)} onEnded={()=>{setPlaying(false);setEnded(true);}}
      onTimeUpdate={event=>setPosition(event.currentTarget.currentTime)}
      onError={()=>setError('Demo audio could not load. Please reload and try again.')}/>
    <div className="phone-call-status" role="status">{ended?'Demo complete':playing?'Playing demo conversation…':started?'Demo paused':'Ready to play the demo'}</div>
    {started&&<time className="phone-call-timer" aria-label="Demo playback time">{Math.floor(position/60).toString().padStart(2,'0')}:{Math.floor(position%60).toString().padStart(2,'0')}</time>}
    <div className="phone-response" aria-live="off"><span>{started?(turn.speaker==='Parent'?'PARENT · SAMPLE REPLY':'SAATH'):'PRERECORDED HINDI DEMO'}</span><p lang="hi">{started?turn.text:'बी पी की दवाई, शाम की सैर और सोने से पहले बी पी की याद।'}</p></div>
    <div className="phone-call-action">
      {!started?<button type="button" className="phone-answer" onClick={play}><span><Phone size={29}/></span>Talk to Saath</button>:<>
        <button type="button" className="demo-playback" onClick={playing?()=>audio.current?.pause():play}>{playing?<Pause size={22}/>:<Play size={22}/>} {playing?'Pause':'Play'}</button>
        <button type="button" className="demo-playback" onClick={()=>{reset();void play();}}><RotateCcw size={19}/>Replay</button>
        <button type="button" className="demo-playback" onClick={reset}><Square size={18}/>Stop</button>
      </>}
    </div>
    {error&&<p className="demo-audio-error" role="alert">{error}</p>}
    <p className="phone-connection-note">Prerecorded demo · both voices and replies are scripted. No phone call or microphone access. Sample answers are not saved.</p>
    <details className="demo-script"><summary>Read the demo script</summary>{script.map((line,index)=><p key={index}><strong>{line.speaker==='Parent'?'Parent (sample reply)':'Saath'}</strong><span lang="hi">{line.text}</span></p>)}</details>
  </div>;
}
