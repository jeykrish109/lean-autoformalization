// Small, non-evaluating parser for the statement fragment emitted by the renderer.
export type Branch = { label: string; kind: string; children: Branch[] };
const levels: Record<string, number> = {
  "↔": 1, "→": 2, "∨": 3, "∧": 4, "=": 6, "≠": 6, "≤": 6, "≥": 6,
  "<": 6, ">": 6, "∣": 6, "+": 7, "-": 7, "*": 8, "/": 8, "%": 8, "^": 9
};
const labels: Record<string,string> = {"→":"Implies","↔":"Iff","∧":"And","∨":"Or","¬":"Not"};
export function parseStatement(code: string): Branch {
  const match = code.match(/\btheorem\s+\S+\s*:\s*([\s\S]+?)\s*:=/);
  if (!match) throw Error("Expected a single named theorem with a typed statement.");
  const input = match[1].replace(/<->/g,"↔").replace(/->/g,"→").replace(/<=/g,"≤").replace(/>=/g,"≥")
    .replace(/\bforall\b/g,"∀").replace(/\bexists_unique\b/g,"∃!").replace(/\bexists\b/g,"∃");
  const tokens = input.match(/∃!|[A-Za-z_][A-Za-z_0-9']*|[0-9]+|[^\s]/gu) || [];
  if (!tokens.length || tokens.length > 180) throw Error("Statement is empty or too large for the tree.");
  let i=0;
  const peek=(): string => tokens[i] ?? "";
  function take(expected?:string){
    const value=peek();
    if(!value || (expected && value!==expected)) throw Error("Unsupported syntax near "+(value||"end of statement"));
    i++; return value;
  }
  const node=(label:string,kind:string,...children:Branch[]):Branch=>({label,kind,children});
  function expression(min=0): Branch {
    const t=take();
    let left:Branch;
    if(["∀","∃","∃!"].includes(t)){
      const groups:string[]=[];
      do {
        const paren=peek()==="(";
        if(paren) take();
        const names:string[]=[];
        while(/^[A-Za-z_]/.test(peek())) names.push(take());
        if(!names.length) throw Error("Expected a typed variable.");
        take(":");
        const type=take();
        if(!/^(Nat|Int|Real|Rat|Prop|ℕ|ℤ|ℝ|ℚ)$/.test(type)) throw Error("Unsupported binder type.");
        if(paren) take(")");
        groups.push(names.join(" ")+" : "+type);
      } while(peek()==="(");
      take(",");
      left=node(t+" "+groups.join(", "),"binder",expression());
    } else if(t==="("){ left=expression();take(")"); }
    else if(t==="¬") left=node("¬ Not","logic",expression(5));
    else if(t==="-") left=node("−","operator",expression(9));
    else if(["Even","Odd","Prime"].includes(t)) left=node(t,"predicate",expression(10));
    else if(/^[a-z][\w']*$|^\d+$|^(True|False)$/.test(t)) left=node(t,"atom");
    else throw Error("Unsupported syntax near "+t);
    while(Object.prototype.hasOwnProperty.call(levels,peek()) && levels[peek()]>=min){
      const op=take(), level=levels[op];
      const right=expression(level+(["→","∧","∨","^"].includes(op)?0:1));
      left=node(labels[op]?op+" "+labels[op]:op,level<5?"logic":"operator",left,right);
      if(level===6 && levels[peek()]===6) throw Error("Chained comparisons are unsupported.");
    }
    return left;
  }
  const tree=expression();
  if(peek()) throw Error("Unsupported syntax near "+peek());
  return tree;
}
