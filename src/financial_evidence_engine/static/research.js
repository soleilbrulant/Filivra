import { $,S,h,div,span,text,small,bold,tag,mono,pre,icon,button,link,select,field,deflist,
  card,blockTitle,title,empty,busy,callout,table,when,fmt,amount,notify,api,modal,drawer,inspect,
  action,basis,sameBasis,provider,label,details,exportButton,downloadFile,evidenceGraph } from "./ui.js";

export function settings(render){
  const options=S.catalog.providers;
  const picker=select("Provider",Object.entries(options).map(([key,v])=>[key,v.label+(v.enabled?"":" · unavailable")]),S.provider,paint);
  const area=div("stack");
  const input=h("input",{type:"text",autocomplete:"off",maxlength:128,placeholder:"Model ID"});
  const save=button("Apply provider",()=>{
    const option=options[picker.value];
    if(option.editable&&!input.value.trim())return notify("Enter the installed model ID.");
    S.provider=picker.value;S.model=option.editable?input.value.trim():"";
    $("#modal").close();render();
  },"btn primary");
  function paint(){
    const id=picker.value,opt=options[id];
    const info={
      scripted:"Deterministic phrase matching for annual questions. Uses no LLM.",
      policy:"A small CPU policy trained on verified plans. It predicts the operation and metric. Start the server with --policy to select a checkpoint.",
      transformer:"A local CPU language model. Start the server with --transformer and a compatible checkpoint. Small test models can produce invalid plans.",
      abstain:"Always declines a request. Use this as a negative control.",
      apple:"Uses Apple Foundation Models on this Mac. Build the helper with make apple and enable Apple Intelligence.",
      ollama:"Use a locally installed Ollama model. Configure FEE_OLLAMA_URL on the server if needed.",
      local:"Uses a loopback chat-completions server with JSON Schema support. Set FEE_LOCAL_URL on the server.",
      remote:"Sends questions to the configured remote HTTPS service. This may incur charges. The server needs FEE_REMOTE_URL, FEE_REMOTE_MODEL and FEE_REMOTE_API_KEY.",
    };
    area.replaceChildren(callout(info[id],id==="remote"?"warning":""));
    input.value=(id===S.provider&&S.model)||opt.model||"";
    if(opt.editable)area.append(field("Installed model",input));
    if(["remote","policy","transformer"].includes(id)&&opt.enabled)area.append(text("Configured model  ·  "+opt.model));
    if(!opt.enabled)area.append(small("This provider is unavailable on the server."));
    save.disabled=!opt.enabled;
  }
  paint();
  modal("Model settings",field("Inference provider",picker),area,
    small("Applies to new questions and benchmarks in this tab. Keep API keys in the server environment."),
    div("controls end",save));
}
const providerButton = render=>button(S.catalog.providers[S.provider].label,()=>settings(render),"btn","settings");

function weights(render){
  const inputs=Object.keys(S.catalog.weights).length && S.catalog.factors.map(k=>{
    const value=h("input",{type:"number",min:"0.00000001",max:"1000",step:"any",value:S.factors[k]||1,"aria-label":label(k)+" weight"});
    const active=h("input",{type:"checkbox",checked:Object.hasOwn(S.factors,k)});
    return {key:k,value,active,node:div("weight",h("label",{class:"check"},active,label(k)),value)};
  });
  const reset=button("Reset defaults",()=>{S.factors={...S.catalog.weights};$("#modal").close();render();});
  const apply=button("Apply weights",()=>{
    const chosen=inputs.filter(i=>i.active.checked);
    if(!chosen.length||chosen.some(i=>!i.value.value||!i.value.validity.valid))
      return notify("Select factors with positive weights.");
    S.factors=Object.fromEntries(chosen.map(i=>[i.key,i.value.value]));
    $("#modal").close();render();
  },"btn primary");
  modal("Composite weights",small("Weights are normalized over the selected factors. Lower leverage and liabilities ratios receive a higher score."),
    div("weights",...inputs.map(i=>i.node)),div("controls end",reset,apply));
}
function factorDetails(company,name) {
  const factor=company.factors[name];
  const entries=factor.inputs.map(key=>{
    const fact=company.facts[key];
    if(!fact)return text("Missing "+key);
    return div("evidence-block",div("spread",bold(label(key.replace("prior.",""))),mono(amount(fact))),
      small((key.startsWith("prior.")?"Prior original · ":"")+fact.concept),
      small("Period end "+when(fact.period_end)),link(fact.accession,fact.filing_url),
      details("Source references",pre(fact.evidence)));
  });
  drawer(label(name),div("proof",span("caption",company.ticker+"  /  FY"+company.period.fiscal_year),
    div("large",amount(factor)),mono(factor.formula)),
    factor.reason&&callout(factor.reason,"warning"),
    deflist([["Exact value",factor.value||"—"],["Rank",factor.rank??"—"],["Oriented z-score",fmt(factor.z,4)],
      ["Preferred direction",label(factor.direction)],["Filing availability",when(factor.available_from,true)],
      ["Inputs captured",when(factor.captured_at,true)],["Eligible under cutoff policy",when(factor.eligible_from,true)]]),
    h("h3",{},"Inputs"),...entries);
}
export async function factorView(main,universe,render,timeNote){
  main.replaceChildren(title("Fundamental factors","Rank verified observations within a selected universe.",...universe),busy());
  const data=await api("factors",{tickers:S.members,year:S.year,weights:S.factors,...basis()});
  main.lastChild.remove();
  const rows=[...data.rows].sort((a,b)=>(a.composite.rank||999)-(b.composite.rank||999));
  if(!rows.length){main.append(empty("No available observations","Change your companies, fiscal year or cutoff."),timeNote);return;}
  const mode=select("Factor display",[["value","Raw values"],["z","Z-scores"],["rank","Ranks"]],"value",show);
  const body=div("");
  function show(type){
    body.replaceChildren(table(["Factor",...rows.map(r=>r.ticker),"Coverage"],
      S.catalog.factors.map(k=>[div("inline",label(k),Object.hasOwn(S.factors,k)?tag("×"+S.factors[k]):null),
        ...rows.map(row=>{
          const item=row.factors[k];
          const value=type==="value"?amount(item):type==="z"?fmt(item.z,3):item.rank??"—";
          const btn=button(String(value),()=>factorDetails(row,k),"number-btn");
          btn.title=item.reason||item.formula;return btn;
        }),data.factor_statistics[k].count+"/"+data.universe.length]),"numeric"));
  }
  show("value");
  main.append(card(blockTitle("Composite ranking",button("Edit weights",()=>weights(render),"btn","settings")),
    div("composite",...rows.map(row=>button([
      span("rank",row.composite.rank?"#"+row.composite.rank:"—"),div("expand",bold(row.ticker),small("Year ended "+when(row.period.end))),
      span("score",fmt(row.composite.value,3)),icon("next",15)],()=>{
        const z=row.composite.component_z;
        drawer(row.ticker+" · Composite score",div("large",fmt(row.composite.value,4)),
          z?deflist(Object.entries(z).map(([k,v])=>[label(k)+" × "+data.weights[k],fmt(v,4)])):text(row.composite.reason),
          text("Weighted mean of direction-adjusted population z-scores on the same complete companies."),
          link("Original annual filing",row.filing_url));
      },"ranking"))),
    div("card-note",data.complete_count+" of "+data.universe.length+" companies have all selected inputs. At least two are required for ranking.")),
    card(blockTitle("Factor matrix",mode),body,div("card-note","Select a value for the formula and supporting disclosures. Each factor uses its own available companies.")));
  if(data.missing.length)main.append(callout("Unavailable at this cutoff: "+data.missing.map(m=>m.ticker).join(", "),"warning"));
  main.append(timeNote,small("User-selected universe. No market prices, portfolio returns or trading costs are inferred."));
}

// The backend supplies exact values, ordering, membership and claim indices.
function compositionView(record){
  const {nodes,order,root,claims}=record.proof;
  const {tickers}=record.validated_plan,final=record.trajectory.final;
  const source=index=>{
    const graph=claims[index],r=graph.measurement;
    return button(r.ticker+" FY"+r.fiscal_year+" · "+label(r.metric),
      ()=>drawer("Preserved evidence",evidenceGraph(graph)),"dependency","layers");
  };
  function value(row,unit){
    if(row.error)return tag(label(row.error),"warn");
    if(unit==="by_column")return small(Object.keys(row.value).length+" columns");
    if(unit==="membership"&&!final.result)return row.value?"Predicates true":"Predicates false";
    if(unit==="membership")return row.value?"Included":"Excluded";
    if(unit==="boolean")return row.value?"True":"False";
    return mono(unit==="pp"?fmt(row.value)+" pp":amount({...row,unit}));
  }
  const result=final.result;
  const paired=record.format==="fee-execution-v4";
  const summary=paired&&result?table(["Operand scope",label(nodes[root].type.measure)],result.rows.map(row=>[
    bold(row.label||row.ticker+" FY"+row.fiscal_year),value(row,result.unit)
  ])):result?.columns?table(["Metric · fiscal basis",...tickers],result.columns.map(id=>{
    const type=nodes[id].type;
    const caption=label(type.measure)+" · FY"+type.years.join("–")+" · "+type.unit;
    return [button(caption,()=>focus(id),"dependency","layers"),
      ...result.rows.map(row=>value({value:row.value[id]},type.unit))];
  })):result?table(["Issuer","Result","Rank"],result.rows.map(row=>[
    bold(row.ticker),value(row,result.unit),row.rank??"—"
  ])):callout(["Result withheld · "+label(final.coverage)+" coverage",
    text("Available intermediate values are shown for inspection only."),
    ...final.failures.map(f=>text(f.ticker+" · "+f.node+" · "+label(f.code)))],"warning");
  const pane=div("node-detail"),controls=new Map();
  function focus(id){
    const node=nodes[id],type=node.type;
    for(const [key,item] of controls)item.setAttribute("aria-pressed",String(key===id));
    pane.replaceChildren(
      div("spread",bold(id+" · "+label(node.op)),tag(label(node.status),node.status==="complete"?"good":"warn")),
      small(label(type.measure)+" · "+type.context+" · FY"+type.years.join("–")+" · "+type.unit),
      mono(node.formula),
      ...(node.threshold!=null?[text("Threshold "+node.threshold+" "+node.unit)]:[]),
      ...(node.inputs?[div("edges",small("Inputs"),node.inputs.map(key=>
        button(key,()=>focus(key),"dependency","layers")))]:[]),
      table(["Issuer","Value","Source claims"],(paired?Object.keys(node.rows):tickers).map(ticker=>{
        const row=node.rows[ticker];
        return [bold(ticker),value(row,type.unit),div("edges",(row.claims||[]).map(source))];
      })),
      details("Exact inputs and results",pre(node)));
  }
  for(const id of order)controls.set(id,button(id,()=>focus(id),"dependency","layers"));
  focus(root);
  const filings=Object.entries(record.verification.accounting||{});
  const checks=filings.length?details("Filing checks · "+filings.length+" accessions",
    table(["Report","Assets = liabilities + equity","Margin agreement"],filings.map(([id,f])=>[
      div("",bold(f.ticker+" FY"+f.fiscal_year),small(id)),
      label(f.checks.balance_sheet_identity.status),label(f.checks.pipeline_agreement.status)
    ]))):null;
  return div("stack",
    bold(label(nodes[root].type.measure)+" · "+tickers.length+" issuers"),summary,
    small("Declared universe · "+tickers.join(", ")),
    record.verification.filings_for_review?.length?
      callout("A filing check failed or was unavailable. Inspect verification before relying on the result.","warning"):null,
    checks,
    bold("Calculation dependencies"),div("edges",[...controls.values()]),pane);
}

function review(record,file){
  const trace=record.trajectory,final=trace.final;
  const current=div("stack");
  const compare=button("Revalidate against workspace",e=>action(e.currentTarget,"Comparing",async()=>{
    const report=await api("revalidate",file);
    current.replaceChildren(bold("Current evidence · "+label(report.status)),details("Comparison",pre(report)));
  }));
  const rerun=button("New run with "+S.provider,e=>action(e.currentTarget,"Running",async()=>{
    downloadFile(await api("rerun",file),"Filivra-new-execution.zip");
    notify("New execution downloaded. Open its ZIP to inspect the new decision.");
  }));
  const composed=["fee-execution-v2","fee-execution-v3","fee-execution-v4"].includes(record.format);
  const proofs=composed?[]:(record.proof?.claims||[]).map(graph=>{
    const r=graph.measurement;
    return button(r.ticker+" FY"+r.fiscal_year+" · "+label(r.metric),
      ()=>drawer("Preserved evidence",evidenceGraph(graph)),"list-row","layers");
  });
  return div("stack",
    tag("Historical reproduction passed","good"),
    record.engine==="financial-evidence-engine/intent.2"||(record.format==="fee-execution-v1"&&!trace.intent_policy)?
      callout("Legacy interpretation. Replay checks the recorded calculation only. Review the original question and scope.","warning"):null,
    small(when(trace.as_of,true)+" · "+(trace.observed_only?"Observed only":"Filing availability")),
    composed?compositionView(record):div("stack",
      bold(trace.requested_question||trace.question),text(final.answer||final.termination_reason)),
    small(label(record.attribution.outcome)+" · "+record.observations.length+" observations"),
    details("Request and validated plan",pre(record.request),pre(record.validated_plan)),
    details(composed?"Operation checks":"Proposal and tools",pre(trace.events)),
    details("Verification and exclusions",pre(record.verification),pre(record.attribution),pre(record.observations)),
    proofs.length?div("list",...proofs):null,compare,current,
    composed?null:details("Run the provider again",small("This sends the resolved question to the selected provider and downloads a separate execution using the saved evidence."),rerun));
}

function transferView(){
  const input=h("input",{type:"file",accept:".zip,application/zip","aria-label":"Execution archive"});
  const status=div("stack");
  input.onchange=()=>status.replaceChildren();
  const check=button("Reproduce offline",e=>action(e.currentTarget,"Reproducing",async()=>{
    const file=input.files?.[0];
    status.replaceChildren();
    if(!file)throw new Error("Select a portable execution ZIP.");
    if(file.size>48*1024*1024)throw new Error("Select an execution up to 48 MiB.");
    const result=await api("reproduce",file);
    if(input.files[0]===file)status.replaceChildren(review(result,file));
  }),"btn","reload");
  return card(blockTitle("Portable execution"),div("padded stack",
    small("Open an execution ZIP using only its preserved evidence. No provider is called during reproduction."),
    input,check,status));
}
function traceView(record,experiment=""){
  const outcome=div("inline");
  const replay=button("Replay tools",e=>action(e.currentTarget,"Replaying",async()=>{
    const response=await api("trajectory",{id:record.run_id,experiment,replay:true});
    outcome.replaceChildren(tag("Tools · "+response.replay.tool_replay,"good"),
      tag("Answer · "+label(response.replay.answer_replay),response.replay.answer_replay==="pass"?"good":"warn"));
  }),"btn","reload");
  const archive=!experiment && record.evidence_set_sha256?button("Download execution",e=>action(e.currentTarget,"Packaging",async()=>{
    downloadFile(await api("portable",{id:record.run_id}),"Filivra-"+record.run_id+".zip");
  }),"btn","layers"):null;
  const items=record.events.map((event,i)=>{
    const name={model:"Plan",operation:label(event.id||"operation"),tool:label(event.name||"tool"),validation:"Arguments checked",failure:"Execution stopped",retry:"Retry"}[event.kind];
    return div("event",span("event-id",String(i+1)),details(div("spread",bold(name),small(event.elapsed_ms!=null?event.elapsed_ms+" ms":event.status||"")),pre(event)));
  });
  return div("stack",div("spread",h("h3",{},"Execution trace"),div("controls",replay,archive)),
    small("Replay tools uses the current workspace."+(archive?" The ZIP includes the question and complete SEC snapshots, including any excluded observations.":"")),outcome,div("events",...items),
    details("Run metadata",pre({id:record.run_id,version:record.version,provider:record.provider,kind:record.kind,as_of:record.as_of,
      observed_only:record.observed_only||false,budget:record.budget,usage:record.final.usage,sha256:record.sha256})));
}
function answer(record,experiment=""){
  const result=record.final;
  const failed=result.status==="failure";
  const cites=result.comparison_evidence?.length?result.comparison_evidence:(result.citations||[]);
  const runLabel=record.kind==="composition"?"Deterministic comparison":record.provider+"  ·  "+result.elapsed_ms+" ms";
  return div("stack",small(runLabel+"  ·  "+
      (record.observed_only?"Observed only":"Filing availability")+"  ·  "+when(record.as_of,true)),
    !experiment && !sameBasis(record) ? callout("This saved question used a different cutoff or retrieval policy. Ask again to use the current settings.","warning") : null,
    div("question",record.requested_question||record.question),
    record.requested_question?small("Resolved request · "+record.question):null,
    div("answer",tag(failed?"Failed":result.termination_reason==="completed"?"Evidence checked":"Abstained",failed?"warn":"good"),
      h("h3",{},result.answer||result.termination_reason)),
    result.termination_reason==="abstained_unsupported" ? small(
      result.scope_guard===true ? "The engine stopped a plan that did not match the question." :
      result.scope_guard===false ? "The selected provider declined this question." :
      "This trace does not identify who declined the question.") : null,
    cites.length?div("list",...cites.map(c=>button([span("ticker",c.ticker),div("expand",bold(label(c.metric)),
      small("FY"+c.fiscal_year+"  ·  "+c.accession)),mono(amount(c)),icon("next",14)],()=>inspect(c),"list-row"))):null,
    traceView(record,experiment));
}
function buildReport(tickers,year,use){
  const symbols=h("input",{"aria-label":"Report tickers",value:tickers.join(", "),placeholder:"Ticker symbols"});
  const periods=h("input",{"aria-label":"Fiscal years",value:String(year)});
  const currency=h("input",{"aria-label":"Reporting currency",value:"USD",maxlength:3});
  const trend=h("input",{type:"checkbox"});
  const options=(S.catalog.metrics||[]).map(metric=>[metric,h("input",{type:"checkbox",
    checked:metric==="revenue"||metric==="net_profit_margin"})]);
  const split=field=>field.value.trim().split(/[,\s]+/);
  const apply=button("Use report plan",e=>action(e.currentTarget,"Validating",async()=>{
    const request={tickers:split(symbols).map(s=>s.toUpperCase().replace(/^\$/,"")),
      years:split(periods).map(y=>/^\d{4}$/.test(y)?Number(y):null),currency:currency.value.trim().toUpperCase(),
      metrics:options.filter(([,box])=>box.checked).map(([metric])=>metric),trend:trend.checked};
    const plan=await api("plan",{request});
    dialog.close();
    use(JSON.stringify(plan,null,2));
  }),"btn primary");
  const dialog=modal("Build annual report",div("stack",
    field("Tickers",symbols,"Use commas to separate issuers. Every issuer needs eligible evidence."),
    div("pair",field("Fiscal years",periods,"Separate years with commas."),field("Reporting currency",currency)),
    bold("Metrics"),div("pair",options.map(([metric,box])=>h("label",{class:"check"},box,label(metric)))),
    h("label",{class:"check"},trend,"Include signed changes between consecutive years"),
    small("Up to 15 columns. Changes in percentage measures use percentage points."),
    apply));
}

function researchControls(query,result,fy){
  const tickers=S.members.length?S.members:(S.ticker?[S.ticker]:[]);
  const use=value=>{
    query.value=value;S.draft=value;result.replaceChildren();query.focus();
  };
  const example=tickers.length?button("Try a report",()=>use("Show revenue and net profit margin for "+
    tickers.map(t=>"$"+t).join(", ")+" in FY"+fy+" using USD."),"link"):null;
  const build=button("Build report",()=>buildReport(tickers,fy,use),"btn","layers");
  const preview=button("Preview plan",e=>action(e.currentTarget,"Validating",async()=>{
    const request=query.value.trim();
    if(!request)throw new Error("Enter a research question or build a report.");
    const plan=await api("plan",{request});
    if(query.value.trim()===request)result.replaceChildren(card(blockTitle("Validated plan"),
      div("padded stack",small("No financial evidence has been selected yet."),pre(plan))));
  }));
  const run=button("Run research",e=>action(e.currentTarget,"Checking and reproducing",async()=>{
    const request=query.value.trim();
    if(!request)throw new Error("Enter a research question or build a report.");
    result.replaceChildren(busy("Executing against eligible evidence…"));
    try{
      const file=await api("research",{request,...basis()});
      const record=await api("reproduce",file);
      const save=button("Download execution",()=>downloadFile(file,"Filivra-"+record.trajectory.run_id+".zip"),"btn","layers");
      result.replaceChildren(card(blockTitle("Research execution",save),div("padded stack",
        small("The ZIP includes the request, SEC snapshots and excluded observations. Save it before leaving."),
        review(record,file))));
    }catch(error){
      result.replaceChildren(callout(error.message,"warning"));
    }
  }),"btn primary","arrow");
  return div("stack",div("spread",bold("Annual research"),example),
    small("Use explicit tickers, fiscal years and currency, or paste a graph. Runs locally without an inference provider."),
    div("controls",build,preview,run));
}

export async function analyst(main,render){
  const query=h("textarea",{rows:3,maxlength:12000,placeholder:"Ask about annual financial facts, growth, margins or comparisons…","aria-label":"Financial question"});
  query.value=S.draft;
  query.oninput=()=>{S.draft=query.value;};
  const result=div("stack");
  const history=div("list");
  const example=S.ticker ? "$"+S.ticker : "", fy=S.year||new Date().getUTCFullYear()-1;
  const questions=example?["What was "+example+"'s net profit margin in FY"+fy+"?",
    "What was "+example+" operating cash flow in FY"+fy+"?",
    ...(S.members.length>=2 && S.members.length<=10?["Compare "+S.members.map(t=>"$"+t).join(", ")+" revenue in FY"+fy+"."]:[])]:[];
  const send=button("Ask analyst",e=>action(e.currentTarget,"Checking evidence",async()=>{
    if(!query.value.trim())return notify("Enter a financial question.");
    if(query.value.trim().startsWith("{"))return notify("Use Run research for structured plans.");
    const trace=await api("ask",{question:query.value,...basis(),...provider(),...(S.members.length?{peers:S.members}:{})});
    S.lastTrace=trace;result.replaceChildren(card(div("padded",answer(trace))));
    query.value="";S.draft="";await updateHistory();
  }),"btn primary","arrow");
  query.onkeydown=e=>{if((e.metaKey||e.ctrlKey)&&e.key==="Enter")send.click();};
  main.replaceChildren(title("Ask analyst","Annual questions with deterministic calculations and source citations.",providerButton(render)),
    div("research-grid",div("stack",card(div("composer",query,
        small(S.members.length?"Implicit ranking uses the Compare selection · "+S.members.join(", "):"Search for a company to start."),
        div("spread",small((S.observed?"Observed only · ":"Filing availability · ")+when(S.date,true)),send)),
        div("padded",researchControls(query,result,fy))),result),
      div("stack",card(blockTitle("Try a question"),questions.length?div("list",...questions.map(q=>button(q,()=>{query.value=q;S.draft=q;query.focus();},"list-row sample"))):div("card-note","Load a company to see examples.")),
        transferView(),card(blockTitle("Recent questions"),history))));
  if(S.lastTrace && sameBasis(S.lastTrace))result.append(card(div("padded",answer(S.lastTrace))));
  async function updateHistory(){
    const data=await api("runs");
    history.replaceChildren(...data.questions.slice(0,10).map(item=>button(
      [div("expand",item.question,small((item.provider||"Deterministic comparison")+" · "+when(item.as_of,true)))],e=>action(e.currentTarget,"Loading",async()=>{
        const {record}=await api("trajectory",{id:item.run_id,experiment:"",replay:false});
        S.lastTrace=record;result.replaceChildren(card(div("padded",answer(record))));
      }),"list-row sample")));
    if(!data.questions.length)history.append(div("card-note","Completed runs will appear here."));
  }
  await updateHistory();
}
function selection(report){
  const count=report.summary.cases;
  // Older single-case reports used "all" for an unspecified split.
  const scope=report.split==="all" && count!==S.catalog.datasets[report.dataset]?"selected":report.split;
  return scope+" · "+count+(count===1?" case":" cases");
}
function reportView(report){
  const r=report.summary;
  const stats=[["Verified",r.verified+" / "+r.cases],["Mean reward",fmt(r.mean_reward,3)],
    ["Tool policy",fmt(100*r.tool_policy_rate,1)+"%"],["Median time",fmt(r.latency_ms.median,1)+" ms"]];
  const cases=report.results.map(item=>[
    button(item.question,e=>action(e.currentTarget,"Loading",async()=>{
      const {record}=await api("trajectory",{id:item.run_id,experiment:report.id,replay:false});
      drawer("Case "+item.id,div("signals",...Object.entries(item.signals).map(([key,v])=>
        tag(label(key)+" · "+(v?"Pass":"Fail"),v?"good":"warn"))),
        deflist([["Expected",label(item.expected_termination)],["Actual",label(item.termination)],["Reward",item.reward]]),
        answer(record,report.id));
    }),"case-btn"),label(item.split),div("",tag(item.verified?"Pass":"Fail",item.verified?"good":"warn"),
      item.scope_guard?small("Host refusal"):null),
    item.reward,item.tool_calls,item.elapsed_ms+" ms"]);
  return div("stack",div("spread flow",div("",h("h2",{},report.provider),small(report.dataset+"  ·  "+label(report.kind)+"  ·  "+when(report.started_at,true))),
    mono(report.id.slice(0,12))),div("stats",...stats.map(([k,v])=>div("stat card",span("stat-name",k),div("medium",v)))),
    r.guard_refusals>0 ? callout("The engine stopped "+r.guard_refusals+" out-of-scope "+
      (r.guard_refusals===1?"plan. ":"plans. ")+r.verified_guard_refusals+" of "+r.guard_refusals+
      " host decisions passed verification and counted toward the total.") :
      r.guard_refusals==null || r.unattributed_refusals>0 ? small("This run lacks complete attribution for unsupported decisions.") : null,
    card(blockTitle("Case verification",tag(selection(report))),table(["Question","Split","Verified","Reward","Calls","Time"],cases,"cases"),
      div("padded",details("Experiment metadata and all signals",pre({id:report.id,hash:report.sha256,dataset_hash:report.dataset_hash,
        runtime:report.runtime,code:report.code_hash,code_hash_policy:report.code_hash_policy||"legacy-cwd-v1",budget:report.budget,reward:report.reward,summary:report.summary,source_ids:report.source_ids})))));
}
function compareRuns(reports){
  const compatible=(a,b)=>a.id!==b.id && a.dataset_hash===b.dataset_hash &&
    JSON.stringify(a.source_ids)===JSON.stringify(b.source_ids);
  const choices=reports.filter(a=>reports.some(b=>compatible(a,b)));
  if(!choices.length){
    drawer("Compare experiments",callout("Run a second experiment with the same dataset, split and source observations."));
    return;
  }
  const describe=r=>r.provider+" · "+r.dataset+" · "+selection(r)+" · "+r.id.slice(0,6);
  const results=div("stack");
  const right=select("After",choices.map(r=>[r.id,describe(r)]),
    choices.find(r=>r.id===S.report)?.id||choices[0].id,match);
  const left=select("Before",[],null,()=>results.replaceChildren());
  function match(){
    const active=choices.find(r=>r.id===right.value);
    left.replaceChildren(...choices.filter(r=>compatible(active,r)).map(r=>h("option",{value:r.id},describe(r))));
    results.replaceChildren();
  }
  match();
  const compare=button("Compare results",e=>action(e.currentTarget,"Comparing",async()=>{
    if(left.value===right.value)return notify("Select different experiments.");
    results.replaceChildren();
    const comparison=await api("compare",{before:left.value,after:right.value});
    results.replaceChildren(
      table(["Measure","Before","After"],[["verified","Verified"],["mean_reward","Mean reward"],
        ["guard_refusals","Host refusals"],["verified_guard_refusals","Verified host refusals"],
        ["tool_calls","Tool calls"],["execution_failures","Execution failures"]].map(([k,name])=>[name,...["before","after"].map(side=>
          fmt(comparison[side][k],k==="mean_reward"?3:0))])),
      deflist([["Change in pass rate",fmt(100*comparison.pass_rate_delta,2)+" pp"],
        ["Improved",comparison.improvements.join(", ")||"None"],["Regressed",comparison.regressions.join(", ")||"None"],
        ["Changed settings",comparison.changed_settings.map(label).join(", ")||"None"]]));
  }),"btn primary","compare");
  drawer("Compare experiments",field("After",right),field("Before",left),small("Only pairs with matching questions and source observations are listed."),compare,results);
}
export async function experiments(main,render){
  const dataset=select("Dataset",Object.entries(S.catalog.datasets).map(([k,v])=>[k,k+" · "+v+" cases"]),
    S.benchmarkDataset,v=>{S.benchmarkDataset=v;});
  const split=select("Split",[["","All cases"],...S.catalog.splits.map(k=>[k,label(k)])],
    S.benchmarkSplit,v=>{S.benchmarkSplit=v;});
  const cost=h("input",{type:"number",step:"any",min:"0",max:"10",value:S.callCost,
    oninput:e=>{S.callCost=e.target.value;}});
  const run=button("Run benchmark",e=>action(e.currentTarget,"Running cases",async()=>{
    if(!cost.value || !cost.validity.valid)return notify("Enter a cost between 0 and 10.");
    const report=await api("benchmark",{dataset:dataset.value,split:split.value,call_cost:cost.value,...provider()});
    S.report=report.id;await render();
  }),"btn primary","play");
  const panel=div("stack",busy("Loading experiment history…"));
  main.replaceChildren(title("Experiments","Verify numerical answers, tool use, evidence and abstention.",providerButton(render)),
    card(div("run-fields",field("Benchmark",dataset),field("Split",split),field("Cost per call",cost),run),
      div("card-note","Each case uses its own frozen cutoff. Cost per call is a reward deduction for each financial tool call.")),panel);
  const {reports,invalid}=await api("runs");
  if(!reports.length){panel.replaceChildren(empty("No completed experiments","Run a benchmark to inspect verification signals and compare results."));return;}
  const output=div("stack");
  const picker=select("Experiment",reports.map(r=>[r.id,r.provider+" · "+r.dataset+" · "+selection(r)+" · "+r.id.slice(0,7)]),
    reports.some(r=>r.id===S.report)?S.report:reports[0].id,show);
  async function show(id){
    S.report=id;output.replaceChildren(busy("Checking experiment integrity…"));
    try{const report=await api("report",{id});if(id===S.report)output.replaceChildren(reportView(report));}
    catch(e){if(id===S.report)output.replaceChildren(callout(e.message,"warning"));}
  }
  panel.replaceChildren(div("spread flow",picker,reports.length>1?button("Compare runs",()=>compareRuns(reports),"btn","compare"):span("")),
    output);
  if(invalid)panel.prepend(callout(invalid+" invalid saved records were skipped.","warning"));
  await show(picker.value);
}

export async function timeMachine(main,years,controls,asOf,render){
  const {ticker,metric,date:as_of,showEvents}=S;
  const picker=select("History metric",S.catalog.metrics.map(m=>[m,label(m)]),metric,v=>{S.metric=v;render();});
  const body=div("stack",busy("Checking both timing policies…"));
  main.replaceChildren(title("Financial Time Machine","One cutoff, two ways to check an annual figure.",...controls),body);
  const data=await api("timeline",{ticker,metric,years,as_of,show_events:showEvents});
  const jump=value=>{S.date=value;return render();};
  const at=value=>value.replace("T"," ").replace(/(?:Z|\+00:00)$/," UTC");
  function cell(r){
    return r?button(amount(r.result),()=>inspect(r),"number-btn"):span("muted","—");
  }
  const rows=years.map(year=>{
    const byYear=r=>r.fiscal_year===year;
    const filed=data.filing.rows.find(byYear),seen=data.observed.rows.find(byYear);
    const gap=data.filing.missing.find(byYear);
    const status=seen?tag("Captured","good"):filed?tag("Later capture","warn"):
      tag(gap?.metric?"Missing inputs":"No eligible filing");
    return [bold("FY "+year),filed?link(when(filed.period.end),filed.filing_url):"—",cell(filed),cell(seen),status];
  });
  function download(group,name){
    return group.rows.length?exportButton(group.rows,[ticker],years,[metric],name):null;
  }
  body.replaceChildren(
    card(blockTitle(ticker+" · Annual history",picker,button(at(data.as_of),asOf,"btn","calendar")),
      table(["Fiscal year","Period end","Filing basis","Captured by cutoff","Coverage"],rows,"time-table"),
      div("controls timeline-tools",download(data.filing,"Export filing basis"),download(data.observed,"Export captured only"))),
    callout("Filing basis uses preserved snapshots filtered by filing availability. The second column of figures also requires every source to have been retrieved by the cutoff. Missing historical SEC API vintages cannot be reconstructed."),
    card(blockTitle("Archive navigation",button(showEvents?"Hide archive dates":"Show archive dates",
      ()=>{S.showEvents=!showEvents;return render();},"btn","time")),
      div("timeline-note",small("Retrospective dates may be later than the cutoff. Select a boundary to change the cutoff across the workspace.")),
      showEvents && table(["Period","Filing eligibility","First complete capture","Check boundary"],data.events.map(e=>[
        bold("FY "+e.year),
        button(at(e.available_from),()=>jump(e.available_from),"link"),
        e.captured_at?button(at(e.captured_at),()=>jump(e.captured_at),"link"):"—",
        button("1 second before",()=>jump(new Date(Date.parse(e.available_from)-1000).toISOString()),"link")
      ]),"time-table"),
      showEvents && div("timeline-note",small("Filing eligibility starts at midnight in New York after both filing and acceptance dates. Capture time is the latest source retrieval in the earliest complete bundle for this metric."))));
}
