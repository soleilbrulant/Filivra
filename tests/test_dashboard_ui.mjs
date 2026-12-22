import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import {inflateRawSync} from "node:zlib";
import {S, amount, exact, fmt, sameBasis, when} from "../src/financial_evidence_engine/static/ui.js";
import {analyst, experiments} from "../src/financial_evidence_engine/static/research.js";

test("show full signed base units without conversion to double", () => {
  assert.equal(exact("9007199254740993.123400"),"9,007,199,254,740,993.123400");
  assert.equal(amount({unit:"USD",value:"-9007199254740993"}),"−$9,007,199,254,740,993");
  assert.equal(amount({unit:"EUR",value:"0.00001"}),"EUR 0.00001");
  assert.equal(amount({unit:"USD",value:null}),"—");
});

test("compact and factor displays use half-even rounding", () => {
  assert.equal(amount({unit:"USD",value:"-391035000000"},true),"−$391.04B");
  assert.equal(amount({unit:"USD",value:"391025000000"},true),"$391.02B");
  assert.equal(amount({unit:"percent",value:"2.015"}),"2.02%");
  assert.equal(amount({unit:"x",value:"1.545"}),"1.54×");
  assert.equal(fmt("99999999999999999999.765"),"99,999,999,999,999,999,999.76");
});

test("preserve the last second before a filing boundary in UTC", () => {
  assert.match(when("2024-11-02T09:29:59+05:30",true),/03:59:59 UTC$/);
});

test("only reuse answers from the same cutoff and observation policy", () => {
  const cutoff={as_of:"2024-11-02T04:00:00Z",observed_only:false};
  assert.ok(sameBasis({as_of:cutoff.as_of},cutoff));
  assert.ok(!sameBasis({...cutoff,as_of:"2024-11-02T04:00:01Z"},cutoff));
  assert.ok(!sameBasis({...cutoff,observed_only:true},cutoff));
});

// Exercise the actual view constructors and handlers without a browser dependency.
// This double tracks child nodes, text and event handlers. Layout is checked in Chrome.
function element(tag) {
  return {
    tag, childNodes: [],
    append(...items){ this.childNodes.push(...items); },
    replaceChildren(...items){ this.childNodes=items; },
    setAttribute(key,value){ this[key]=value; },
    addEventListener(key,handler){ this[key]=handler; },
    showModal(){ this.open=true; },
    get text(){ return this.childNodes.map(c=>c?.text??c).join(" "); },
    find(name,match=""){
      if(this.tag===name && this.text.includes(match))return this;
      for(const child of this.childNodes){
        const target=child?.find?.(name,match);
        if(target)return target;
      }
    },
  };
}

test("render a checked answer and replay both question and benchmark trajectories", async t=>{
  const original={...S}, initialFetch=globalThis.fetch;
  t.after(()=>{Object.assign(S,original);globalThis.fetch=initialFetch;delete globalThis.document;});
  const main=element("main"), drawer=element("dialog");
  globalThis.document={
    createElement:element, createElementNS:(_ns,tag)=>element(tag),
    querySelector:selector=>selector==="#drawer"?drawer:null,
  };
  const question="What was Apple's net profit margin in FY2024?";
  S.date="2025-06-01T00:00:00Z";
  S.catalog={providers:{scripted:{label:"Scripted baseline"}},datasets:{"annual-v1":24},splits:["train"]};
  const record={run_id:"test-run",provider:"scripted",as_of:S.date,question,events:[],
    final:{status:"success",termination_reason:"completed",answer:"AAPL FY2024: 23.97%.",
      citations:[{ticker:"AAPL",fiscal_year:2024,metric:"net_profit_margin",unit:"percent",
        value:"23.97",accession:"0000320193-24-000123"}]}};
  const report={id:"test-experiment",provider:"scripted",dataset:"annual-v1",split:"all",
    summary:{cases:1,verified:1,tool_policy_rate:1,mean_reward:"1",latency_ms:{}},
    results:[{id:"a-margin",run_id:record.run_id,question,split:"train",verified:true,signals:{}}]};
  const requests=[];
  globalThis.fetch=async (url,options)=>{
    const body=JSON.parse(options.body);
    requests.push([url,body]);
    const data={"/api/runs":{questions:[],reports:[report]}, "/api/ask":record,
      "/api/report":report,"/api/trajectory":{record,replay:{tool_replay:"pass",answer_replay:"pass"}}};
    assert.ok(Object.hasOwn(data,url));
    return {ok:true,json:async()=>data[url]};
  };
  async function click(root,label){
    const button=root.find("button",label);
    assert.ok(button,"Missing button "+label);
    await button.click({currentTarget:button});
  }
  await analyst(main,()=>{});
  main.find("textarea").value=question;
  await click(main,"Ask analyst");
  assert.match(main.text,/23\.97%/);
  assert.match(main.text,/0000320193-24-000123/);
  await click(main,"Replay tools");
  assert.deepEqual(requests.at(-1),["/api/trajectory",{id:record.run_id,experiment:"",replay:true}]);
  assert.match(main.text,/Answer · Pass/);
  S.observed=true;
  await analyst(main,()=>{});
  assert.doesNotMatch(main.text,/23\.97%/);
  await experiments(main,()=>{});
  assert.match(main.text,/selected · 1 case/);
  await click(main,question);
  assert.ok(drawer.open);
  assert.doesNotMatch(drawer.text,/different cutoff/);
  await click(drawer,"Replay tools");
  assert.deepEqual(requests.at(-1),["/api/trajectory",{id:record.run_id,experiment:report.id,replay:true}]);
  assert.match(drawer.text,/Answer · Pass/);
});

test("keep the same benchmark, split and cost across provider changes and reruns", async t=>{
  const original={...S}, initialFetch=globalThis.fetch;
  t.after(()=>{Object.assign(S,original);globalThis.fetch=initialFetch;delete globalThis.document;});
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag),querySelector:()=>null};
  const main=element("main"),runs=[];
  const render=()=>experiments(main,render);
  S.catalog={providers:{scripted:{label:"Scripted"},abstain:{label:"Always abstain"}},
    datasets:{"annual-v1":24,"history-v1":6},splits:["train","dev"]};
  globalThis.fetch=async (url,options)=>{
    if(url==="/api/benchmark")runs.push(JSON.parse(options.body));
    return {ok:true,json:async()=>url==="/api/runs"?{reports:[]}:{id:"test-run"}};
  };
  await render();
  main.find("select","history-v1").change({target:{value:"history-v1"}});
  main.find("select","All cases").change({target:{value:"dev"}});
  main.find("input").input({target:{value:"0.125"}});
  S.provider="abstain";
  await render();
  for(let i=0;i<2;i++){
    const button=main.find("button","Run benchmark");
    main.find("input").validity={valid:true};
    await button.click({currentTarget:button});
    assert.deepEqual(runs[i],{dataset:"history-v1",split:"dev",call_cost:"0.125",provider:"abstain",model:""});
  }
});

test("inspect graph edges and reject stale exports", async t=>{
  const {evidenceGraph,sameClaims}=await import("../src/financial_evidence_engine/static/ui.js");
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag)};
  t.after(()=>{delete globalThis.document;});
  const graph=evidenceGraph({root:"claim",nodes:{
    fact:{label:"Net income",kind:"fact",inputs:[],data:{value:"9007199254740993",unit:"USD"}},
    claim:{label:"Reported income",kind:"claim",inputs:["fact"],data:{value:"9007199254740993",unit:"USD"}}
  }});
  assert.match(graph.text,/Depends on/);
  graph.find("button","Net income").click();
  assert.match(graph.text,/Used by/);
  assert.match(graph.text,/9007199254740993 USD/);
  const row={ticker:"TEST",metric:"net_income",bundle_ids:["a"],result:{unit:"USD",value:"9007199254740993"}};
  const packet={claims:[{measurement:row}]};
  assert.ok(sameClaims([row],packet));
  assert.ok(!sameClaims([{...row,bundle_ids:["b"]}],packet));
  assert.ok(!sameClaims([{...row,result:{...row.result,value:"9007199254740992"}}],packet));
});

test("download a replayable JSON packet with the displayed clock and exact amounts", async t=>{
  const {exportButton}=await import("../src/financial_evidence_engine/static/ui.js");
  const row={ticker:"TEST",cik:"0000000001",fiscal_year:2024,metric:"revenue",accession:"test",
    as_of:"2026-03-01T00:00:00+00:00",time_basis:"observed_snapshots",
    bundle_ids:["hash"],result:{unit:"USD",value:"9007199254740993"}};
  const packet={sha256:"ab".repeat(32),claims:[{measurement:row}]};
  let body,download,blob;
  const notice={classList:{add(){}}};
  t.after(()=>{delete globalThis.document;});
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    assert.equal(url,"/api/export");
    body=JSON.parse(options.body);
    return {ok:true,json:async()=>packet};
  });
  t.mock.method(globalThis,"setTimeout",()=>0);
  t.mock.method(URL,"createObjectURL",b=>{blob=b;return "blob:test";});
  globalThis.document={
    body:element("body"),querySelector:s=>s==="#notice"?notice:null,
    createElement:tag=>tag==="a"?{...element(tag),click(){download=this.download;},remove(){}}:element(tag),
    createElementNS:(_ns,tag)=>element(tag)
  };
  const button=exportButton([row],["TEST"],[2024],["revenue"]);
  await button.click({currentTarget:button});
  assert.deepEqual(body,{tickers:["TEST"],years:[2024],metrics:["revenue"],as_of:row.as_of,observed_only:true});
  assert.equal(download,"Filivra-TEST-abababababab.json");
  assert.deepEqual(JSON.parse(await blob.text()),packet);
  assert.match(notice.textContent,/Exported 1 claim/);
});

test("time machine keeps the capture clock exact and hides future navigation by default", async t=>{
  const {timeMachine}=await import("../src/financial_evidence_engine/static/research.js");
  const original={...S};
  t.after(()=>{Object.assign(S,original);delete globalThis.document;});
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag)};
  const main=element("main"), available="2024-11-02T04:00:00+00:00", captured="2026-01-02T12:30:00.123456+00:00";
  Object.assign(S,{catalog:{metrics:["revenue"]},ticker:"TEST",metric:"revenue",date:available,showEvents:false});
  t.mock.method(globalThis,"fetch",async (url,options)=>{
    assert.equal(url,"/api/timeline");
    const req=JSON.parse(options.body);
    assert.deepEqual(req,{ticker:"TEST",years:[2024],metric:"revenue",as_of:S.date,show_events:S.showEvents});
    const row={fiscal_year:2024,period:{end:"2024-09-30"},filing_url:"https://www.sec.gov/archive",result:{value:"9007199254740993",unit:"USD"}};
    return {ok:true,json:async()=>({
      as_of:req.as_of,filing:{rows:Date.parse(req.as_of)>=Date.parse(available)?[row]:[],missing:[]},
      observed:{rows:req.as_of===captured?[row]:[]},
      events:req.show_events?[{year:2024,available_from:available,captured_at:captured}]:undefined
    })};
  });
  const render=()=>timeMachine(main,[2024],[],()=>{},render);
  await render();
  assert.match(main.text,/Later capture/);
  assert.doesNotMatch(main.text,/123456|Export captured only/);
  await main.find("button","Show archive dates").click();
  await main.find("button","1 second before").click();
  assert.equal(S.date,"2024-11-02T03:59:59.000Z");
  assert.match(main.text,/No eligible filing/);
  assert.doesNotMatch(main.text,/9,007,199/);
  await main.find("button","12:30:00.123456 UTC").click();
  assert.equal(S.date,captured);
  assert.equal(main.text.match(/9,007,199,254,740,993/g).length,2);
  assert.match(main.text,/Export captured only/);
});

test("transfer a question, inspect historical proof, compare the current store and explicitly rerun", async t=>{
  const original={...S}, main=element("main"), notice={classList:{add(){}}}, clicks=[], downloads=[];
  t.after(()=>{Object.assign(S,original);delete globalThis.document;});
  S.date="2025-06-01T00:00:00Z"; S.provider="scripted"; S.observed=false; S.lastTrace=null;
  S.catalog={providers:{scripted:{label:"Scripted"}}};
  const trace={run_id:"frozen",provider:"scripted",as_of:S.date,question:"Apple FY2024 revenue?",
    evidence_set_sha256:"test",events:[],final:{status:"success",termination_reason:"completed",answer:"Checked amount"}};
  const packet={format:"fee-execution-v1",trajectory:trace,request:{scope:{}},validated_plan:{metric:"revenue"},verification:{claims:"pass"},
    attribution:{outcome:"scripted_success"},observations:[{}],proof:{claims:[{measurement:{ticker:"AAPL",fiscal_year:2024,metric:"revenue"}}]}};
  const zip=new Blob(["test"],{type:"application/zip"});
  t.mock.method(globalThis,"setTimeout",()=>0);
  t.mock.method(URL,"createObjectURL",blob=>{assert.equal(blob,zip);return "blob:fixture";});
  globalThis.document={
    body:element("body"),querySelector:key=>key==="#notice"?notice:null,
    createElement:tag=>tag==="a"?{...element(tag),click(){downloads.push(this.download);},remove(){}}:element(tag),
    createElementNS:(_ns,tag)=>element(tag)
  };
  t.mock.method(globalThis,"fetch",async (url,{body,headers})=>{
    clicks.push(url);
    if(["/api/reproduce","/api/revalidate","/api/rerun"].includes(url)){
      assert.equal(body,zip);assert.equal(headers["Content-Type"],"application/zip");
    }
    if(url==="/api/rerun")assert.equal(headers["X-FEE-Provider"],"scripted");
    else assert.equal(headers["X-FEE-Provider"],undefined);
    if(url==="/api/portable")assert.deepEqual(JSON.parse(body),{id:"frozen"});
    return {ok:true,json:async()=>({"/api/ask":trace,"/api/runs":{questions:[]},
      "/api/reproduce":packet,"/api/revalidate":{status:"conflict"}}[url]),blob:async()=>zip};
  });
  const click=async name=>{
    const target=main.find("button",name);
    assert.ok(target,name);await target.click({currentTarget:target});
  };
  await analyst(main,()=>{});
  main.find("textarea").value=trace.question;
  await click("Ask analyst");await click("Download execution");
  assert.equal(downloads[0],"Filivra-frozen.zip");
  const input=main.find("input");input.files=[zip];
  await click("Reproduce offline");
  assert.match(main.text,/Historical reproduction passed/);
  assert.match(main.text,/Legacy interpretation. Replay checks the recorded calculation only/);
  assert.match(main.text,/AAPL FY2024/);
  assert.ok(!clicks.includes("/api/rerun"));
  await click("Revalidate against workspace");
  assert.match(main.text,/Current evidence · Conflict/);
  await click("New run with scripted");
  assert.equal(downloads[1],"Filivra-new-execution.zip");
  input.onchange();assert.doesNotMatch(main.text,/Historical reproduction passed/);
});

test("inspect real composed records, follow claim links and distinguish withheld rankings", async t=>{
  const original={...S},main=element("main"),drawer=element("dialog");
  t.after(()=>{Object.assign(S,original);delete globalThis.document;});
  S.catalog={providers:{scripted:{label:"Scripted"}}};S.lastTrace=null;S.provider="scripted";
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag),
    querySelector:key=>key==="#drawer"?drawer:null};
  let record;
  t.mock.method(globalThis,"fetch",async url=>{
    assert.ok(["/api/runs","/api/reproduce"].includes(url));
    return {ok:true,json:async()=>url==="/api/runs"?{questions:[]}:record};
  });
  await analyst(main,()=>{});
  const click=async title=>{
    const item=main.find("button",title);
    assert.ok(item,"Missing "+title);await item.click({currentTarget:item});
  };
  async function loadSample(name){
    // Only the first deflated member of these fixed fixtures. The HTTP test covers ZIP validation.
    const bytes=readFileSync(new URL("../experiments/composition-v1/"+name+".zip",import.meta.url));
    const start=30+bytes.readUInt16LE(26);
    assert.equal(bytes.toString("ascii",30,start),"execution.json");
    record=JSON.parse(inflateRawSync(bytes.subarray(start,start+bytes.readUInt32LE(18)),
      {maxOutputLength:8*1024*1024}));
    main.find("input").files=[new Blob([bytes],{type:"application/zip"})];
    await click("Reproduce offline");
    assert.match(main.text,/Historical reproduction passed/);
    assert.ok(!main.find("button","New run with"));
  }
  await loadSample("profitability-change");
  assert.match(main.text,/GOOGL 4.60 pp 1 MSFT 1.81 pp 2 AAPL -1.33 pp 3/);
  await click("change");assert.match(main.text,/current percent − previous percent/);
  assert.match(main.text,/4.59702236452548123883783619049426/);
  await click("AAPL FY2023");assert.match(drawer.text,/Preserved evidence/);
  assert.match(drawer.text,/0000320193-23-000106/);
  await loadSample("growth-and-margin");
  assert.match(main.text,/AAPL Excluded.*MSFT Included.*GOOGL Excluded/);
  await click("fast");assert.match(main.text,/Threshold 10 percent/);
  await loadSample("historical-cutoff");
  assert.match(main.text,/Result withheld · Partial coverage/);
  assert.match(main.text,/GOOGL · current · Filing after cutoff/);
  assert.ok(!main.find("button","GOOGL FY2024"));
});

test("render only the selected v4 issuer-year pairs and open each original claim", async t=>{
  const original={...S},main=element("main"),drawer=element("dialog");
  t.after(()=>{Object.assign(S,original);delete globalThis.document;});
  // Project two real preserved claims into the v4 view model. The browser test
  // exercises actual paired ZIP generation and verification against the backend.
  const bytes=readFileSync(new URL("../experiments/research-v1/annual-report.zip",import.meta.url));
  const start=30+bytes.readUInt16LE(26);
  assert.equal(bytes.toString("ascii",30,start),"execution.json");
  const report=JSON.parse(inflateRawSync(bytes.subarray(start,start+bytes.readUInt32LE(18)),
    {maxOutputLength:8*1024*1024}));
  const pairs=[["AAPL",2023],["MSFT",2024]];
  const claims=pairs.map(([ticker,fy])=>report.proof.claims.find(({measurement:r})=>
    r.ticker===ticker&&r.fiscal_year===fy&&r.metric==="revenue"));
  const rows=claims.map(({measurement:r},i)=>({
    ticker:r.ticker,fiscal_year:r.fiscal_year,value:r.result.value,claims:[i]}));
  const accounting=Object.fromEntries(claims.map(({measurement:r})=>
    [r.accession,report.verification.accounting[r.accession]]));
  const comparison={type:{measure:"revenue",unit:"USD",years:[2023,2024],context:"duration"},
    op:"report",formula:"Report only the ordered issuer-year selections",status:"complete",
    rows:Object.fromEntries(rows.map(row=>[row.ticker+" FY"+row.fiscal_year,row]))};
  const record={format:"fee-execution-v4",trajectory:{as_of:report.request.as_of,events:[],
    final:{coverage:"complete",result:{unit:"USD",rows}}},
    request:{original:"Compare Apple FY2023 revenue and Microsoft FY2024 revenue."},
    validated_plan:{tickers:pairs.map(([ticker])=>ticker)},attribution:report.attribution,
    observations:report.observations.filter(o=>Object.hasOwn(accounting,o.accession)),
    verification:{accounting},proof:{order:["comparison"],root:"comparison",nodes:{comparison},claims}};
  S.catalog={providers:{scripted:{label:"Scripted"}}};S.lastTrace=null;S.provider="scripted";
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag),
    querySelector:key=>key==="#drawer"?drawer:null};
  t.mock.method(globalThis,"fetch",async url=>{
    assert.ok(["/api/runs","/api/reproduce"].includes(url));
    return {ok:true,json:async()=>url==="/api/runs"?{questions:[]}:record};
  });
  await analyst(main,()=>{});
  const click=async title=>{
    const item=main.find("button",title);
    assert.ok(item,"Missing "+title);await item.click({currentTarget:item});
  };
  main.find("input").files=[new Blob([bytes],{type:"application/zip"})];
  await click("Reproduce offline");
  assert.match(main.text,/Operand scope Revenue AAPL FY2023 \$383,285,000,000 MSFT FY2024 \$245,122,000,000/);
  assert.match(main.text,/Filing checks · 2 accessions/);
  assert.doesNotMatch(main.text,/AAPL FY2024|MSFT FY2023|Legacy interpretation|New run with/);
  await click("AAPL FY2023 · Revenue");assert.match(drawer.text,/0000320193-23-000106/);
  await click("MSFT FY2024 · Revenue");assert.match(drawer.text,/0000950170-24-087843/);
});

test("research mode previews a typed plan, checks the ZIP and links each trend to its filing", async t=>{
  const original={...S},main=element("main"),drawer=element("dialog");
  t.after(()=>{Object.assign(S,original);delete globalThis.document;});
  const bytes=readFileSync(new URL("../experiments/research-v1/margin-trend.zip",import.meta.url));
  const start=30+bytes.readUInt16LE(26);
  const record=JSON.parse(inflateRawSync(bytes.subarray(start,start+bytes.readUInt32LE(18)),
    {maxOutputLength:8*1024*1024}));
  const archive=new Blob([bytes],{type:"application/zip"});
  S.catalog={providers:{remote:{label:"Remote HTTPS"}}};S.lastTrace=null;S.provider="remote";
  S.observed=false;S.date=record.request.as_of;
  globalThis.document={createElement:element,createElementNS:(_ns,tag)=>element(tag),
    querySelector:key=>key==="#drawer"?drawer:null};
  const routes=[];
  t.mock.method(globalThis,"fetch",async (url,{body,headers})=>{
    routes.push(url);
    assert.equal(headers["X-FEE-Provider"],undefined);
    if(url==="/api/research")assert.deepEqual(JSON.parse(body),{
      request:record.request.original,as_of:S.date,observed_only:false});
    if(url==="/api/reproduce"||url==="/api/revalidate")assert.equal(body,archive);
    return {ok:true,json:async()=>({"/api/runs":{questions:[]},"/api/plan":record.validated_plan,
      "/api/reproduce":record,"/api/revalidate":{status:"unchanged"}}[url]),blob:async()=>archive};
  });
  await analyst(main,()=>{});
  const click=async title=>{
    const item=main.find("button",title);
    assert.ok(item,"Missing "+title);await item.click({currentTarget:item});
  };
  main.find("textarea").value=record.request.original;
  await click("Preview plan");
  assert.match(main.text,/fee-composition-v2/);
  assert.doesNotMatch(main.text,/Historical reproduction passed/);
  await click("Run research");
  assert.match(main.text,/Historical reproduction passed/);
  assert.match(main.text,/Filing checks · 6 accessions/);
  assert.match(main.text,/\$7,750,000,000/);
  assert.match(main.text,/-1.33 pp/);
  assert.ok(main.find("button","Download execution"));
  assert.ok(!main.find("button","New run with"));
  await click("Change in net profit margin");
  assert.match(main.text,/current percent − previous percent/);
  await click("GOOGL FY2024");
  assert.match(drawer.text,/0001652044-25-/);
  await click("Revalidate against workspace");
  assert.match(main.text,/Current evidence · Unchanged/);
  assert.deepEqual(routes,["/api/runs","/api/plan","/api/research","/api/reproduce","/api/revalidate"]);
});
