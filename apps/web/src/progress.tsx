import React, {useState} from 'react';
import {Activity, Footprints, Pill, Settings2} from 'lucide-react';
type Row=Record<string,any>;
type Day={date:string;medicines:Row[];readings:Row[];walk?:Row;count:number};
function dateInZone(timezone:string){return new Intl.DateTimeFormat('en-CA',{timeZone:timezone,year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).reduce((r,p)=>({...r,[p.type]:p.value}),{} as Record<string,string>);}
function shift(date:string,days:number){const d=new Date(date+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+days);return d.toISOString().slice(0,10);}
function label(date:string){return new Date(date+'T12:00:00Z').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});}
function latest(rows:Row[],key:(r:Row)=>string){const result=new Map<string,Row>();for(const row of rows){const k=key(row),prior=result.get(k);if(!prior||String(row.confirmed_at||row.created_at||'')>String(prior.confirmed_at||prior.created_at||''))result.set(k,row);}return [...result.values()];}
function readingText(r:Row){return r.answer.status==='measured'?(r.kind==='bp'?`${r.answer.systolic} / ${r.answer.diastolic} mmHg`:`${r.answer.value} ${r.answer.unit}`):String(r.answer.status).replaceAll('_',' ');}
export function CareProgress({data,plan,compact=false}:{data:Row;plan:Row|null;compact?:boolean}){
 const timezone=plan?.config?.timezone||data.profile.timezone||'Asia/Kolkata';
 const parts=dateInZone(timezone),today=`${parts.year}-${parts.month}-${parts.day}`;
 const [selected,setSelected]=useState<string|null>(null);
 const config=plan&&plan.version>0?plan.config:null;
 const doses=latest(data.checkins||[],r=>[r.date,r.medicine_id,r.dose_time||r.period].join(':')).filter(r=>r.confirmed===true);
 const observations=latest((data.observations||[]).filter((r:Row)=>r.confirmed_at&&['bp','sugar','walk'].includes(r.kind)),r=>[r.reported_for_date,r.kind,r.question?.reading_context||''].join(':'));
 function day(date:string):Day{const medicines=doses.filter(r=>r.date===date),reports=observations.filter(r=>r.reported_for_date===date),readings=reports.filter(r=>r.kind!=='walk'),walk=reports.find(r=>r.kind==='walk');return {date,medicines,readings,walk,count:medicines.filter(r=>r.status==='taken').length+readings.filter(r=>r.answer.status==='measured').length+(walk?.answer.status==='yes'?1:0)};}
 const current=day(today),taken=current.medicines.filter(r=>r.status==='taken').length,measured=current.readings.filter(r=>r.answer.status==='measured').length;
 const dailyDoses=config?.medicine_times?.reduce((n:number,r:Row)=>n+r.times.length,0)||0;
 const checks=config?[dailyDoses>0,config.ask_bp,config.ask_sugar,config.ask_walk].filter(Boolean).length:0;
 const walk=current.walk?.answer.status;
 const cards=[{icon:Pill,label:compact?'Medicines taken':'Medicines taken today',value:String(taken),detail:dailyDoses?`${dailyDoses} dose${dailyDoses===1?'':'s'} scheduled daily`:config?'Medicine timings not configured':plan?'Save medicine timings to track doses':'Medicine timings unavailable'},
 {icon:Activity,label:compact?'Readings recorded':'Readings recorded today',value:String(measured),detail:config?`${[config.ask_bp&&'BP',config.ask_sugar&&'Sugar'].filter(Boolean).join(' + ')||'Reading checks not'} configured`:'Reading checks not configured'},
 {icon:Footprints,label:compact?'Your walk':'Walk today',value:walk==='yes'?'Yes':walk==='no'?'No':walk==='unsure'?'Unsure':'—',detail:walk==='yes'&&current.walk?.answer.minutes?`${current.walk.answer.minutes} minutes reported`:walk?'Parent-confirmed answer':config?.ask_walk?'No confirmed answer yet':'Walk check not configured'}];
 if(!compact)cards.push({icon:Settings2,label:'Checks configured',value:`${checks} / 4`,detail:config?(config.enabled?(plan?.setup?.ready&&plan?.setup?.scheduler_enabled?'Automatic calls enabled':'Calling connection unavailable'):'Saved plan · automatic calls paused'):plan?'No saved call plan':'Configuration unavailable'});
 const firstDate=shift(today,-29),weekday=new Date(firstDate+'T12:00:00Z').getUTCDay(),start=shift(firstDate,-weekday);
 const weeks=Math.ceil((weekday+30)/7);
 const days=Array.from({length:weeks*7},(_,i)=>day(shift(start,i))),chosen=selected&&selected>=firstDate&&selected<=today?day(selected):null;
 const total=days.filter(d=>d.date>=firstDate&&d.date<=today).reduce((n,d)=>n+d.count,0);
 return <section className={'care-progress '+(compact?'compact-progress':'')} aria-label={compact?'Your progress today':'Family care progress'}>
  {compact&&<div className="progress-title"><h2>Your day, at a glance</h2><span>{label(today)}</span></div>}
  <div className="progress-cards">{cards.map(c=><div className="progress-card" key={c.label}><span className="progress-icon"><c.icon size={21}/></span><span className="progress-label">{c.label}</span><strong>{c.value}</strong><small>{c.detail}</small></div>)}</div>
  {!compact&&<>
   <div className="progress-configuration" aria-label="Saved check configuration"><span>Saved checks</span>{[['Medicine timings',dailyDoses>0],['Blood pressure',config?.ask_bp],['Blood sugar',config?.ask_sugar],['Daily walk',config?.ask_walk]].map(([name,enabled])=><span key={String(name)} className={'config-chip '+(enabled?'configured':'')}>{String(name)} · {config?(enabled?'Configured':'Not configured'):plan?'Not configured':'Unavailable'}</span>)}</div>
   <div className="activity-calendar monthly-calendar" style={{'--calendar-weeks':weeks} as React.CSSProperties}><div className="progress-title"><div><p className="eyebrow">SMALL STEPS, EVERY DAY</p><h2>Care activity</h2><p>{total} confirmed activit{total===1?'y':'ies'} over the last 30 days</p></div><span>{timezone}</span></div>
    <div className="calendar-scroll"><div className="calendar-months">{Array.from({length:weeks},(_,i)=>{const date=i===0?firstDate:shift(start,i*7);return <span key={date}>{i===0||date.slice(0,7)!==shift(date,-7).slice(0,7)?new Date(date+'T12:00:00Z').toLocaleDateString('en',{month:'short',timeZone:'UTC'}):''}</span>;})}</div><div className="calendar-body"><div className="calendar-weekdays">{['Sun','','Tue','','Thu','','Sat'].map((s,i)=><span key={i}>{s}</span>)}</div><div className="calendar-cells" role="group" aria-label="Daily confirmed care activity">{days.map(d=>d.date<firstDate||d.date>today?<span key={d.date} className="calendar-padding" aria-hidden="true"/>:<button type="button" key={d.date} disabled={d.date>today} className={'calendar-day level-'+Math.min(d.count,4)+(d.date>today?' future':'')} aria-pressed={d.date===chosen?.date} aria-label={`${label(d.date)}: ${d.count} confirmed activities`} title={`${label(d.date)} · ${d.count} confirmed activities`} onClick={()=>setSelected(d.date)}/>)}</div></div></div>
    <div className="calendar-footer"><p>Taken doses, measured BP/sugar and walks reported as done. Previews are excluded.</p><div className="calendar-legend"><span>Less</span>{[0,1,2,3,4].map(n=><i key={n} className={'level-'+n}/>)}<span>More</span></div></div>
    <div className="day-summary" aria-live="polite">{chosen?<><strong>{label(chosen.date)}</strong><span>{chosen.medicines.filter(r=>r.status==='taken').length} taken dose(s) · {chosen.readings.filter(r=>r.answer.status==='measured').length} measured reading(s) · Walk: {chosen.walk?String(chosen.walk.answer.status).replaceAll('_',' '):'unconfirmed'}</span>
     {!!chosen.medicines.length&&<ul>{chosen.medicines.map(r=><li key={r.id}>{r.medicine_name} · {r.dose_time||r.period} · {r.status}</li>)}</ul>}
     {!!chosen.readings.length&&<ul>{chosen.readings.map(r=><li key={r.id}>{r.kind==='bp'?'BP':'Blood sugar'}: {readingText(r)}</li>)}</ul>}
     {!chosen.medicines.length&&!chosen.readings.length&&!chosen.walk&&<p>No confirmed reports for this day.</p>}
     </>:<p>Select a day to see confirmed reports.</p>}
    </div>
   </div>
  </>}
  <p className="progress-note">{compact?'Today in '+timezone+'. ':''}Only confirmed reports count. Missing reports stay unconfirmed.</p>
 </section>;
}
