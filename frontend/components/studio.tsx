"use client";

import {useEffect,useRef,useState} from "react";
import examples from "../lib/examples.json";
import {api,decode,post,type Run,type Candidate,type Output} from "../lib/platform";
import {parseStatement,type Branch} from "../lib/tree";

const paths = {
  upload:"M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5",
  arrow:"M4 12h16m-6-6 6 6-6 6",
  copy:"M8 8h12v13H8zM4 16H3V3h12v1",
  save:"M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  tree:"M9 3h6v5H9zM3 16h6v5H3zm12 0h6v5h-6zM12 8v4M6 16v-4h12v4",
  layers:"m2 7 10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5",
  check:"m4 12 5 5L20 6", code:"m7 6-6 6 6 6m10-12 6 6-6 6M14 3l-4 18"
};
function Icon({name}:{name:keyof typeof paths}){
  return <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}
const tabs=["Syntax tree","Evidence","Diagnostics","Timing"];
const seconds=(ms?:number)=>ms==null?"—":(ms/1000).toFixed(2)+" s";
function Leaf({item}:{item:Branch}){
  const [closed,set]=useState(false);
  const label=<span className={"node "+item.kind}>{item.label}{closed?" …":""}</span>;
  return <li>{item.children.length?<button aria-expanded={!closed} onClick={()=>set(!closed)}>{label}</button>:label}
    {!closed&&!!item.children.length&&<ul>{item.children.map((child,i)=><Leaf item={child} key={i}/>)}</ul>}</li>;
}
function Tree({code}:{code:string}){
  try{
    const tree=parseStatement(code);
    return <><div className="graph"><ul><Leaf item={tree}/></ul></div>
      <p className="foot">Statement AST · Parsed locally from Lean source. Click a parent to collapse it.</p></>;
  }catch(e){return <p className="pad">Tree unavailable. {String(e)} The Lean source remains available above.</p>}
}
function Details({d,c,tab}:{d:Output;c:Candidate;tab:string}){
  const id=c.candidate_id;
  const e=d.semantic_evidence?.find(v=>v.candidate_id===id);
  const test=d.counterexample_checks?.find(v=>v.candidate_id===id);
  if(tab===tabs[0])return <Tree code={c.lean_code} key={c.lean_code}/>;
  if(tab===tabs[1])return <div className="pad">
    <h3>Backtranslation</h3><p>{e?.backtranslation||(id===d.best_candidate?.candidate_id&&d.backtranslation)||"No backtranslation for this candidate."}</p>
    <div className="stats"><span>Schema similarity<b>{e?.similarity==null?"—":(100*e.similarity).toFixed(1)+"%"}</b></span>
      <span>Model judgment<b>{e?.label||"Unrated"}</b></span><span>Score change<b>{e?e.base_score+" → "+c.score:"—"}</b></span></div>
    <p>{e?.reason} {e?.issue}</p>
    <h3>Bounded counterexample search</h3><p>{test?.reason||"No test recorded"}</p>
    {test?.witness!=null&&<pre>{JSON.stringify(test.witness,null,2)}</pre>}
    <h3>Selection</h3><p>{d.selection_reason} Initial choice {d.initial_candidate_id||"—"} · Cluster {c.equivalence_cluster_id||"—"} · Sources {d.candidate_sources?.[id]?.join(", ")||"—"}</p>
    {d.equivalence_checks?.filter(v=>[v.candidate_a,v.candidate_b].includes(id)).map((v,i)=><p key={i}>{v.candidate_a} / {v.candidate_b} · {v.relation}</p>)}
    <details><summary>Extracted structure</summary><pre>{JSON.stringify(d.structured,null,2)}</pre></details>
    <p>Similarity and model judgments are heuristic. Bounded search cannot establish a proof.</p></div>;
  if(tab===tabs[2])return <div className="pad"><h3>Candidate checks</h3>
    <p>{c.rejection_reasons.join(" · ")||"No rejection reasons recorded."}</p>
    <p>{[c.uses_sorry&&"Uses sorry",c.uses_admit&&"Uses admit",c.uses_axiom&&"Uses axiom"].filter(Boolean).join(" · ")}</p>
    <h3>Compiler stdout</h3><pre>{c.stdout||"Empty"}</pre><h3>Compiler stderr</h3><pre>{c.stderr||"Empty"}</pre></div>;
  const times=Object.entries(d.timings||{}).filter(([k])=>k!=="total_ms").sort((a,b)=>b[1]-a[1]);
  return <div className="pad"><h3>Pipeline total · {seconds(d.timings?.total_ms)}</h3>
    {d.sampling_decision&&<p>{d.sampling_decision.reason} · {d.sampling_decision.requested_candidates} extra samples requested</p>}
    {times.map(([k,t])=><div className="bar" key={k}><span>{k.replace(/_ms$/,"").replaceAll("_"," ")}</span><progress max={d.timings?.total_ms||1} value={t}/><code>{t<10?t.toFixed(2)+" ms":seconds(t)}</code></div>)}</div>;
}
function Source({code}:{code:string}){
  return <pre className="source">{code.split("\n").map((line,i)=><span className="line" key={i}><i>{i+1}</i><span>{line.split(/(\b(?:theorem|by|import|sorry|Even|Odd)\b|∀|∃!?|ℕ|ℤ|ℝ|ℚ|→|↔|∧|¬)/).map((s,k)=>k%2?<em className={s==="sorry"?"warn":/^(theorem|by|import)$/.test(s)?"keyword":"math"} key={k}>{s}</em>:s)}</span></span>)}</pre>;
}
const sampleNames=["Odd product","Greater witness","Unique zero","Negated parity","Two candidates · archive"];
function sample(i:number){return decode(examples[i],i===4?"Archived run":"Saved example")}
const defaultCode="theorem add_zero (n : Nat) : n + 0 = n := by\n  rfl";
type Check={success:boolean;exit_code:number;stdout:string;stderr:string};
export default function Studio(){
  const [view,setView]=useState("Formalize"),[mode,setMode]=useState("adaptive");
  const [run,setRun]=useState<Run>(()=>sample(0)),[text,setText]=useState(examples[0].theorem);
  const [pick,setPick]=useState(""),[tab,setTab]=useState(tabs[0]),[msg,setMsg]=useState("");
  const [status,setStatus]=useState("Checking"),[busy,setBusy]=useState(false),[elapsed,tick]=useState(0);
  const [lean,setLean]=useState(defaultCode),[check,setCheck]=useState<Check|null>(null);
  const [copied,copy]=useState(false);
  const file=useRef<HTMLInputElement>(null),control=useRef<AbortController|null>(null);
  const d=run.details, best=d.best_candidate?.candidate_id;
  const c=d.candidates.find(x=>x.candidate_id===(pick||best))||d.candidates[0];
  const verify=view==="Verify Lean";
  useEffect(()=>{
    let active=true;
    async function ping(){
      try { const r=await fetch(api+"/health",{signal:AbortSignal.timeout(3000)});
        if(active)setStatus(r.ok?"Connected":"Offline"); }
      catch { if(active)setStatus("Offline"); }
    }
    ping();const t=setInterval(ping,30000);
    return ()=>{active=false;clearInterval(t);control.current?.abort()};
  },[]);
  function load(next:Run){
    setRun(next);setText(next.theorem);setPick("");setTab(tabs[0]);setMsg("");copy(false);
    const m=next.details.sampling_decision?.mode;
    if(m&&["fast","adaptive","full"].includes(m)) setMode(m);
  }
  async function submit(){
    if(busy||!(verify?lean:text).trim())return;
    const ctrl=new AbortController();control.current=ctrl;setBusy(true);setMsg("");tick(0);
    if(verify)setCheck(null);
    const start=Date.now(),t=setInterval(()=>tick(Math.floor((Date.now()-start)/1000)),1000);
    try{
      if(verify)setCheck(await post("/verify",{code:lean},ctrl.signal));
      else load(decode(await post("/formalize",{theorem:text.trim(),sampling_mode:mode},ctrl.signal),"Live result",text.trim()));
      setStatus("Connected");
    }catch(e){
      setMsg(ctrl.signal.aborted?"Stopped waiting. The server may still be working.":e instanceof TypeError?"Cannot reach "+api+". Start FastAPI and open this app on localhost:3000.":String(e));
    }finally{clearInterval(t);setBusy(false);control.current=null}
  }
  function save(){
    const url=URL.createObjectURL(new Blob([JSON.stringify(run,null,2)],{type:"application/json"}));
    const a=document.createElement("a");a.href=url;a.download="lean-result.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  return <><header><div className="wrap top">
    <div className="brand"><span>λ</span>Lean Studio</div>
    <nav>{["Formalize","Verify Lean"].map(v=><button disabled={busy} key={v} aria-pressed={view===v} onClick={()=>{setView(v);setMsg("")}}>{v}</button>)}</nav>
    <div className="status" title={api}><i className={status==="Connected"?"live":""}/>API {status.toLowerCase()}</div>
  </div></header>
  <main className="wrap">
    <div className="intro"><div><h1>{verify?"Lean verifier":"Formalization workspace"}</h1>
      <p>{verify?"Check a Lean file and inspect the compiler output.":"Translate mathematical statements into Lean 4 and inspect each candidate."}</p></div>
      {!verify&&<><input hidden type="file" ref={file} accept=".json" onChange={async e=>{
        const f=e.target.files?.[0];e.target.value="";if(!f)return;
        try{if(f.size>5000000)throw Error("Choose a record below 5 MB.");
          load(decode(JSON.parse(await f.text()),"Imported record"))}catch(err){setMsg(String(err))}
      }}/><button className="outline" disabled={busy} onClick={()=>file.current?.click()}><Icon name="upload"/>Open run</button></>}
    </div>
    {msg&&<p className="error" role="alert">{msg}</p>}
    <div className="grid"><div className="stack">
      <section className="card pad">
        <div className="row"><h2>{verify?"Lean source":"Statement"}</h2>
        {!verify&&<select aria-label="Load saved example" disabled={busy} value="" onChange={e=>load(sample(Number(e.target.value)))}>
          <option value="" disabled>Examples</option>{sampleNames.map((s,i)=><option key={s} value={i}>{s}</option>)}</select>}</div>
        <textarea aria-label={verify?"Lean source":"Statement"} disabled={busy} className={verify?"editor":""} spellCheck={false}
          value={verify?lean:text} placeholder="Enter a mathematical statement…" onKeyDown={e=>{if(e.key==="Enter"&&(e.metaKey||e.ctrlKey)){e.preventDefault();submit()}}}
          onChange={e=>{if(verify){setLean(e.target.value);setCheck(null)}else setText(e.target.value)}}/>
        {!verify&&<><h3>Search mode</h3><div className="switch">{["fast","adaptive","full"].map(m=><button key={m} disabled={busy} aria-pressed={mode===m} onClick={()=>setMode(m)}>{m}</button>)}</div>
        <p className="note">{mode==="adaptive"?"Adjusts sampling to statement complexity.":mode==="fast"?"Uses the initial structure without extra sampling.":"Requests up to six additional model samples."}</p></>}
        {busy?<button className="primary" onClick={()=>control.current?.abort()}>Stop waiting · {elapsed}s</button>:
        <button className="primary" disabled={!(verify?lean:text).trim()} onClick={submit}>{verify?"Check Lean":"Formalize"}<Icon name="arrow"/></button>}
      </section>
      {!verify&&<section className="card pad"><div className="row"><h2><Icon name="layers"/>Candidates</h2><b className="count">{d.candidates.length}</b></div>
        <p className="note">Select a candidate to inspect its statement.</p>{d.candidates.map(x=><button className="candidate" key={x.candidate_id} aria-pressed={c===x} onClick={()=>{setPick(x.candidate_id);copy(false)}}>
          <span>{x.candidate_id}{x.candidate_id===best&&<small>Selected</small>}<br/><sub>{!x.compiles?"Lean error":x.rejection_reasons.length?"Rejected":"Elaborated"}</sub></span><span>{x.score}<sub> pts</sub></span></button>)}
        {!best&&<p>No eligible selection. Inspect candidate diagnostics.</p>}
        <div className="row note"><span>{d.sampling_decision?.mode||"Unknown"} mode</span><span>{seconds(d.timings?.total_ms)} total</span></div>
      </section>}
    </div>
    {verify?<section className="card pad"><h2>Compiler output</h2><p>{busy?"Waiting for Lean…":!check?"Submit the source to see diagnostics.":(check.success?"Compiled":"Failed")+" · Exit "+check.exit_code}</p>
      {check&&<><h3>Stdout</h3><pre>{check.stdout||"Empty"}</pre><h3>Stderr</h3><pre>{check.stderr||"Empty"}</pre></>}
      <p className="note">Compilation permits placeholders such as sorry. Only submit trusted Lean code.</p></section>:
    <section className="card output"><div className="pad">
      <div className="row"><h2>Lean output</h2><small className="badge">{busy?"Previous result":run.source}</small>
      <button aria-label="Download result" title="Download result" onClick={save}><Icon name="save"/></button></div>
      <p className="caption">{run.theorem||"Imported statement"}{!busy&&text!==run.theorem?" · Input changed":""}</p>
      {c&&<><div className="codebox"><div className="codehead"><Icon name="code"/>{c.candidate_id} · Lean 4
        <button onClick={async()=>{try{await navigator.clipboard.writeText(c.lean_code);copy(true);setTimeout(()=>copy(false),1800)}catch{setMsg("Clipboard unavailable. Select the code to copy it.")}}}><Icon name={copied?"check":"copy"}/>{copied?"Copied":"Copy"}</button></div><Source code={c.lean_code}/></div>
        <div className="row below"><span className={c.compiles&&!c.rejection_reasons.length?"ok":"bad"}>{!c.compiles?"Compile failed":c.rejection_reasons.length?"Elaborated · Rejected":"Elaborated"}</span>
        {(c.uses_sorry||c.uses_admit||c.uses_axiom)&&<span className="warning">Proof incomplete</span>}
        <button disabled={busy} onClick={()=>{setLean(c.lean_code);setCheck(null);setView("Verify Lean");setMsg("")}}>Edit in verifier <Icon name="arrow"/></button></div></>}
      </div>
      {c?<><div className="tabs">{tabs.map(t=><button key={t} aria-pressed={t===tab} onClick={()=>setTab(t)}>{t===tabs[0]&&<Icon name="tree"/>}{t}</button>)}</div>
      <Details d={d} c={c} tab={tab}/></>:<pre className="pad">{JSON.stringify(d.structured,null,2)}</pre>}</section>}
    </div>
  </main></>
}
