import assert from "node:assert/strict";
import {test} from "node:test";
import {readFileSync} from "node:fs";
import {parseStatement} from "../lib/tree.ts";
import {decode,post} from "../lib/platform.ts";
const examples=JSON.parse(readFileSync(new URL("../lib/examples.json",import.meta.url)));
const tree=body=>parseStatement("theorem t : "+body+" := by sorry");
test("all saved examples and archived alternatives parse",()=>{
 for(const record of examples)for(const c of decode(record,"test").details.candidates) assert.ok(parseStatement(c.lean_code));
});
test("binder scope and right associative implication",()=>{
 const t=tree("∀ m n : ℕ, Odd m → Odd n → Odd (m * n)");
 assert.equal(t.children[0].children[1].label,"→ Implies");
 assert.equal(t.children[0].children[1].children[1].children[0].label,"*");
});
test("negated conjunction and nested witnesses",()=>{
 assert.equal(tree("¬ (Odd n ∧ Even n)").children[0].label,"∧ And");
 assert.equal(tree("∀ n : ℕ, ∃ m : ℕ, m > n").children[0].label,"∃ m : ℕ");
});
test("unsupported syntax produces a fallback",()=>assert.throws(()=>tree("∀ n : ℕ, fn n")));
test("invalid records rejected",()=>{
 assert.throws(()=>decode({},"test"));
 assert.throws(()=>decode({...examples[0].details,timings:{x:"none"}},"test"));
});
test("archived witness remains linked to rejected candidate",()=>{
 const d=decode(examples.at(-1),"test").details;
 assert.equal(d.counterexample_checks[1].candidate_id,d.candidates[1].candidate_id);
 assert.deepEqual(d.counterexample_checks[1].witness.assignment,{m:1,n:0});
});
test("formalize request and API error",async t=>{
 const data={theorem:"Test",sampling_mode:"fast"};
 const mock=t.mock.method(globalThis,"fetch",async(url,init)=>{
   assert.ok(url.endsWith("/formalize"));assert.deepEqual(JSON.parse(init.body),data);
   return new Response(JSON.stringify(examples[0].details));
 });
 const signal=new AbortController().signal;
 assert.equal(decode(await post("/formalize",data,signal),"live").details.candidates.length,1);
 mock.mock.mockImplementation(async()=>new Response("bad request",{status:422}));
 await assert.rejects(post("/formalize",data,signal),/422/);
});

test("hybrid sources and warnings",()=>{
 const c={candidate_id:"cand1",lean_code:"example",rejection_reasons:[],soft_warnings:["review"]};
 const data={candidates:[c],candidate_origins:{cand1:["fewshot","structured"]}};
 assert.equal(decode(data,"test").details.candidates[0].soft_warnings[0],"review");
 assert.throws(()=>decode({...data,candidate_origins:{cand1:[{}]}},"test"));
});
