export type Candidate = {
  timed_out?:boolean; candidate_id:string; lean_code:string; compiles:boolean; stdout:string; stderr:string;
  score:number; uses_sorry:boolean; uses_admit:boolean; uses_axiom:boolean; rejection_reasons:string[];
  soft_warnings?:string[]; ranking_points?:Record<string,number>;
  equivalence_cluster_id?:string; equivalence_cluster_size?:number;
};
export type Evidence = {candidate_id:string; base_score:number; similarity:number|null; adjustment:number;
  label:string|null; reason:string|null; issue:string|null; backtranslation:string|null};
export type Output = {
  candidates:Candidate[]; best_candidate:Candidate|null; initial_candidate_id?:string|null;
  backtranslation?:string; structured:unknown; selection_reason?:string; semantic_evidence?:Evidence[];
  candidate_origins?:Record<string,string[]>|null;
  candidate_sources?:Record<string,number[]>; timings?:Record<string,number>;
  counterexample_checks?:{candidate_id:string; tested:boolean; passed:boolean; reason:string; witness:unknown}[];
  equivalence_checks?:{candidate_a:string;candidate_b:string;relation:string}[];
  sampling_decision?:{mode:string;reason:string;requested_candidates:number};
};
export type Run = {theorem:string;details:Output;source:string};
export const api = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";
export async function post(route:string, body:unknown, signal:AbortSignal){
  const res=await fetch(api+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal});
  const raw=await res.text();
  if(!res.ok) throw Error("HTTP "+res.status+" · "+raw.slice(0,600));
  return JSON.parse(raw);
}
export function decode(value:unknown, source:string, text=""):Run {
  const record=value as Partial<Run>;
  const d=(record?.details??value) as Output;
  if(!Array.isArray(d?.candidates) || !d.candidates.every(c=>typeof c?.lean_code==="string" && typeof c?.candidate_id==="string" && Array.isArray(c?.rejection_reasons)))
    throw Error("Choose a pipeline record with candidates or a /formalize response.");
  const strings=(v:unknown)=>Array.isArray(v)&&v.every(x=>typeof x==="string");
  if(Object.values(d.candidate_origins||{}).some(v=>!strings(v))||
     d.candidates.some(c=>c.soft_warnings!=null&&!strings(c.soft_warnings)))
    throw Error("Invalid hybrid diagnostics.");
  for(const group of [d.counterexample_checks,d.equivalence_checks,d.semantic_evidence])
    if(group!=null && (!Array.isArray(group)||group.some(item=>!item||typeof item!=="object"))) throw Error("Invalid evidence list.");
  // Fail closed on imported nested values that cannot safely render as text.
  const printable=(v:unknown)=>v==null || ["number","boolean","string"].includes(typeof v);
  if(![d.selection_reason,d.sampling_decision?.mode,d.sampling_decision?.reason,d.backtranslation,
      d.initial_candidate_id,d.sampling_decision?.requested_candidates].every(printable)
      || d.candidates.some(c=>![c.stdout,c.stderr,c.score,c.equivalence_cluster_id,...c.rejection_reasons].every(printable))
      || d.semantic_evidence?.some(e=>![e.label,e.reason,e.issue,e.backtranslation,e.base_score,e.similarity].every(printable))
      || d.counterexample_checks?.some(c=>!printable(c.reason))
      || d.equivalence_checks?.some(c=>![c.candidate_a,c.candidate_b,c.relation].every(printable))
      || Object.values(d.candidate_sources||{}).some(v=>!Array.isArray(v)||!v.every(Number.isInteger))
      || Object.values(d.timings||{}).some(v=>!Number.isFinite(v)))
    throw Error("Malformed result fields.");
  return {theorem:String(record.theorem||text),details:d,source};
}
