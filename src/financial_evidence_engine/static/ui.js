// All dynamic text is inserted as text nodes. No provider or filing content becomes markup.
export const $ = (selector) => document.querySelector(selector);
export const S = {
  catalog: null, ticker: null, year: null, date: "", observed: false,
  members: [], compareYears: 1, historyYears: 5, showEvents:false, route: "overview", metric: "revenue", provider: "scripted", model: "",
  factors: {}, lastTrace: null, report: null, draft: "", epoch: 0,
  benchmarkDataset: "annual-v1", benchmarkSplit: "", callCost: "0",
};
export const names = {
  revenue: "Revenue", net_income: "Net income", operating_cash_flow: "Operating cash flow",
  total_assets: "Total assets", total_liabilities: "Total liabilities",
  shareholders_equity: "Shareholders’ equity", net_profit_margin: "Net profit margin",
  revenue_growth: "Revenue growth", previous_revenue: "Prior revenue", cash_flow_margin: "Cash flow margin",
  cash_conversion: "Cash conversion", liabilities_to_assets: "Liabilities / assets",
  financial_leverage: "Financial leverage", return_on_assets: "Return on assets",
  return_on_equity: "Return on equity",
};
export const label = (v) => names[v] || String(v).replaceAll("_", " ").replace(/^./, c=> c.toUpperCase());
export const companies = () => S.catalog.companies;
export const current = () => companies().find(c => c.ticker === S.ticker);
export const basis = () => ({as_of: S.date, observed_only: S.observed});
export const sameBasis = (trace,cutoff=basis()) => trace.as_of===cutoff.as_of &&
  (trace.observed_only??false)===cutoff.observed_only;
export const provider = () => ({provider: S.provider, model: S.model});
export const yearList = () => [...new Set(companies().flatMap(c=>c.years))].sort((a,b)=>b-a);

export function h(tag, attrs={}, ...children) {
  const node = document.createElement(tag);
  for (const [key,value] of Object.entries(attrs)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child != null && child !== false) node.append(child);
  }
  return node;
}
export const div = (cls,...kids) => h("div",{class:cls},...kids);
export const span = (cls,...kids) => h("span",{class:cls},...kids);
export const text = (...kids) => h("p",{},...kids);
export const small = (...kids) => h("small",{},...kids);
export const bold = (...kids) => h("strong",{},...kids);
export const tag = (txt,cls="") => span("tag "+cls,txt);
export const mono = (txt) => h("code",{},txt);
export const pre = (obj) => h("pre",{},JSON.stringify(obj,null,2));
export const details = (title,...body) => h("details",{},h("summary",{},title),...body);
export function svg(tag, attrs={}, ...kids) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,String(v)));
  node.append(...kids);
  return node;
}
const icons = {
  overview: "M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z",
  compare: "M4 19V9h5v10zM15 19V4h5v15zM2 22h20",
  factors: "m3 17 6-7 4 3 8-9m-6 0h6v6M4 21h16",
  analyst: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-6 4V6a2 2 0 0 1 2-2zM8 9h8M8 13h5",
  experiments: "M9 3h6M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M8 14h8",
  evidence: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h6",
  data: "M4 6a8 3 0 1 0 16 0 8 3 0 0 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0",
  settings: "M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6",
  add:"M12 5v14M5 12h14", close:"m6 6 12 12M6 18 18 6",
  arrow:"M4 12h16m-6-6 6 6-6 6",next:"m9 5 7 7-7 7",down:"m6 9 6 6 6-6",
  external:"M14 3h7v7M21 3 10 14m0-9H4v15h15v-6",
  calendar:"M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M8 15h3",
  check:"m5 12 4 4L19 6", shield:"M12 2 3 6v6q1 7 9 10 8-3 9-10V6zM8 12l3 3 5-6",
  time:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  reload:"M20 11a8 8 0 1 0-2 7M20 4v7h-7",play:"M6 4v16l14-8z",
  info:"M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v6m0-10v.5",
  layers:"m3 7 9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4",
  menu:"M3 6h18M3 12h18M3 18h18",link:"m9 15 6-6m-5-2 3-3a5 5 0 0 1 7 7l-3 3m-3 3-3 3a5 5 0 0 1-7-7l3-3",
};
export const icon = (name,size=18) => svg("svg",{width:size,height:size,viewBox:"0 0 24 24",
  stroke:"currentColor","stroke-width":1.8,fill:"none","stroke-linecap":"round",
  "stroke-linejoin":"round","aria-hidden":"true"},svg("path",{d:icons[name]}));
export function button(title, onClick, cls="btn", sym=null) {
  return h("button",{type:"button",class:cls,onclick:onClick},sym && icon(sym,16),title);
}
export function link(title,url) {
  if (!/^https:\/\/(www|data)\.sec\.gov\//.test(url)) return span("muted","Invalid link");
  return h("a",{class:"link",href:url,target:"_blank",rel:"noopener noreferrer"},title,icon("external",14));
}
export function select(title,items,value,onChange) {
  const node = h("select",{"aria-label":title,onchange:e=>onChange?.(e.target.value)},
    items.map(x => h("option",{value:x[0]},x[1])));
  if (value != null) node.value = String(value);
  return node;
}
export const field = (name,input,help) => h("label",{class:"field"},span("label",name),input,help&&small(help));
export const deflist = rows => h("dl",{},rows.map(([k,v])=>[h("dt",{},k),h("dd",{},v)]));
export const card = (...kids) => h("section",{class:"card"},...kids);
export const blockTitle = (title,...extra) => div("card-title",h("h2",{},title),...extra);
export const title = (name,subtitle,...extra) => div("page-title",div("",h("h1",{},name),text(subtitle)),div("controls",...extra));
export const empty = (title,body,...extra) => div("empty",icon("layers",30),h("h3",{},title),text(body),...extra);
export const busy = (message="Checking source evidence…")=>div("loading",span("spinner"),message);
export const callout = (content,cls="") => div("callout "+cls,icon("info",16),div("",content));
export const table = (head,rows,cls="") => div("scroll",h("table",{class:cls},
  h("thead",{},h("tr",{},head.map(k=>h("th",{scope:"col"},k)))),
  h("tbody",{},rows.map(r=>h("tr",{},r.map(c=>h("td",{},c)))))));
export const when = (value,clock=false) => value ? new Intl.DateTimeFormat("en-US",{
  year:"numeric", month:"short", day:"numeric", timeZone:"UTC",
  ...(clock ? {hour:"2-digit", minute:"2-digit", second:"2-digit", hourCycle:"h23"} : {}),
}).format(new Date(value)) + (clock ? " UTC" : "") : "—";
export const exact = number => {
  const [whole,decimal] = String(number).split(".");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g,",") + (decimal ? "." + decimal : "");
};
export const fmt = (number,places=2) => number==null ? "—" : new Intl.NumberFormat("en-US",
  {minimumFractionDigits:places,maximumFractionDigits:places,roundingMode:"halfEven"}).format(number);
export function amount(item,compact=false) {
  if (!item || item.value == null) return "—";
  const {value,unit} = item;
  if (unit==="percent") return (item.display_value || fmt(value))+"%";
  if (unit==="x") return fmt(value)+"×";
  const base = unit==="USD" ? "$" : unit+" ";
  const digits=String(value).replace(/^-/,"");
  const places=digits.split(".")[0].length;
  const suffix=[[12,"T"],[9,"B"],[6,"M"],[3,"K"]].find(([n])=>places>n);
  const shown=compact && suffix ? fmt(digits+"e-"+suffix[0])+suffix[1] : exact(digits);
  return (String(value).startsWith("-") ? "−":"")+base+shown;
}
let noticeTimer;
export function notify(message) {
  const open = $("dialog[open] .dialog-content");
  if(open){
    let alert = open.querySelector(".feedback");
    if(!alert){
      alert = h("div",{class:"feedback",role:"alert"});
      open.append(alert);
    }
    alert.replaceChildren(callout(message,"warning"));
    alert.scrollIntoView({block:"nearest"});
    return;
  }
  const node = $("#notice");
  node.textContent=message; node.classList.add("show");
  clearTimeout(noticeTimer);
  noticeTimer=setTimeout(()=>node.classList.remove("show"),4500);
}
export async function api(route,body={}) {
  const upload=body instanceof Blob;
  const headers={"Content-Type":upload?"application/zip":"application/json","X-FEE-Client":"workbench"};
  if(route==="rerun"){
    headers["X-FEE-Provider"]=S.provider;
    headers["X-FEE-Model"]=S.model||"";
  }
  const response=await fetch("/api/"+route,{method:"POST",headers,body:upload?body:JSON.stringify(body)});
  if(response.ok && (route==="portable" || route==="rerun" || route==="research"))return response.blob();
  const data=await response.json();
  if (!response.ok) throw new Error((data.code?label(data.code)+" · ":"")+(data.error || "Request failed."));
  return data;
}
export function dialog(kind,heading,...kids) {
  const node=$("#"+kind);
  node.scrollTop=0;
  const close=button(icon("close"),()=>node.close(),"icon-btn");
  close.setAttribute("aria-label","Close");
  node.replaceChildren(div("dialog-head",h("h2",{},heading),close),div("dialog-content",...kids));
  node.setAttribute("aria-label",heading);
  if (!node.open) node.showModal();
  return node;
}
export const drawer = (name,...kids) => dialog("drawer",name,...kids);
export const modal = (name,...kids) => dialog("modal",name,...kids);
export async function action(btn,waiting,work) {
  const saved=[...btn.childNodes];
  $("dialog[open] .feedback")?.remove();
  btn.disabled=true;
  btn.replaceChildren(span("spinner"),waiting);
  try { return await work(); }
  catch(error) { notify(error.message); }
  finally { btn.replaceChildren(...saved); btn.disabled=false; }
}
// Graph edges and signed decimal results come from the verified backend.
export function evidenceGraph(graph) {
  const {nodes,root}=graph,wrap=div("evidence-graph"),inspector=div("node-detail");
  const targets=new Map();
  const order=Object.keys(nodes).reverse();
  function nodeLabel(node){
    if(node.kind!=="snapshot")return node.label;
    const url=node.data.source_url;
    if(url.includes("/companyfacts/"))return "SEC company facts";
    if(url.includes("/submissions/"))return url.includes("-submissions-")?"SEC archive · "+node.label:"SEC filing history";
    return "SEC ticker directory";
  }
  function edge(key){return button(nodeLabel(nodes[key]),()=>focus(key),"dependency","layers");}
  function focus(key){
    const {kind,data,inputs}=nodes[key],title=nodeLabel(nodes[key]);
    const dependents=order.filter(k=>nodes[k].inputs.includes(key));
    for(const [id,btn] of targets)btn.setAttribute("aria-pressed",String(id===key));
    inspector.replaceChildren(div("spread",bold(title),tag(label(kind))),
      ...(data.checks?Object.entries(data.checks).map(([k,v])=>div("spread",small(label(k)),tag(label(v.status),v.status==="pass"?"good":"warn"))):[]),
      ...(data.formula?[mono(data.formula)]:[]),
      ...(data.value!=null?[mono(data.value+" "+data.unit)]:[]),
      ...(data.source_url?[link(kind==="filing"?"Original 10-K":"SEC source",data.source_url)]:[]),
      ...(inputs.length?[span("caption","Depends on"),div("edges",...inputs.map(edge))]:[]),
      ...(dependents.length?[span("caption","Used by"),div("edges",...dependents.map(edge))]:[]),
      details("Node data",pre(data)));
  }
  const path=div("node-path");
  for(const key of order){
    const node=nodes[key],data=node.data;
    const btn=button([span("node-dot"),span("expand",small(label(node.kind)),bold(nodeLabel(node))),
      data.value!=null?mono(amount(data,true)):icon("next",14)],()=>focus(key),"graph-node");
    targets.set(key,btn);
    path.append(btn);
  }
  wrap.append(blockTitle("Evidence graph",tag(order.length+" nodes")),inspector,
    small("Select an input or follow its links to the claim."),path);
  focus(root);
  return wrap;
}
export function sameClaims(displayed,packet){
  if(displayed.length!==packet.claims.length)return false;
  const key=r=>JSON.stringify([r.ticker,r.cik,r.fiscal_year,r.metric,r.accession,r.time_basis,r.as_of,
    r.bundle_ids,r.result.unit,r.result.value,r.result.display_value]);
  const visible=new Set(displayed.map(key));
  return visible.size===displayed.length && packet.claims.every(c=>visible.delete(key(c.measurement)));
}
export function downloadFile(blob,name){
  const url=URL.createObjectURL(blob);
  const download=h("a",{href:url,download:name});
  document.body.append(download);
  download.click();download.remove();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
}
export function exportButton(rows,tickers,years,metrics,title="Export analysis"){
  const first=rows[0];
  return button(title,e=>action(e.currentTarget,"Rechecking",async()=>{
    const packet=await api("export",{tickers,years,metrics,as_of:first.as_of,
      observed_only:first.time_basis==="observed_snapshots"});
    if(!sameClaims(rows,packet))throw new Error("Evidence changed. Refresh the displayed analysis first.");
    const blob=new Blob([JSON.stringify(packet)+"\n"],{type:"application/json"});
    const name="Filivra-"+(tickers.length===1?tickers[0]:"comparison")+"-"+packet.sha256.slice(0,12)+".json";
    downloadFile(blob,name);
    notify("Exported "+packet.claims.length+(packet.claims.length===1?" claim":" claims")+" · SHA-256 "+packet.sha256.slice(0,12));
  }),"btn","layers");
}

export async function inspect(row) {
  const box=div("stack",busy());
  const existing=$("#drawer");
  if(existing.open){
    const pane=existing.querySelector(".dialog-content");
    const previous=[...pane.childNodes], heading=existing.getAttribute("aria-label");
    const top=existing.scrollTop;
    drawer("Source evidence",button("Back to "+heading,()=>{
      drawer(heading,...previous);
      existing.scrollTop=top;
    },"link"),box);
  }else drawer("Source evidence",box);
  try {
    const item=await api("evidence",{ticker:row.ticker,year:row.fiscal_year,metric:row.metric,
      as_of:row.as_of,observed_only:row.time_basis==="observed_snapshots"});
    const {measurement:r,filing:f,raw}=item;
    if ((row.bundle_ids && row.bundle_ids[0]!==r.bundle_ids[0]) || (row.accession && row.accession!==r.accession) ||
        (row.exact_value && row.exact_value!==r.result.value)) throw new Error("Observation changed. Replay or refresh first.");
    const facts=Object.entries(r.facts).map(([metric,fact])=>div("evidence-block",
      div("spread",bold(label(metric)),mono(amount(fact))),
      small(fact.concept),small(fact.period_start ? when(fact.period_start)+" – "+when(fact.period_end) : when(fact.period_end)),
      link("SEC companyfacts",fact.source_url),
      details("Parsed SEC row and hash",pre(raw[metric]),span("caption","SHA-256"),mono(fact.sha256),
        small("Retrieved "+fact.retrieved_at))));
    box.replaceChildren(div("proof",span("caption",r.ticker+"  /  FY"+r.fiscal_year),
      h("h3",{},label(r.metric)),div("large",amount(r.result)),
      r.result.formula && mono(r.result.formula),r.result.display_value && small("Exact result "+r.result.value+"%")),
      deflist([["Filing",link("View original 10-K",f.source_url)],["Accession",mono(f.accession)],
        ["Period",when(r.period.start)+" – "+when(r.period.end)],["Filed",when(f.filed)],
        ["Raw acceptance",mono(f.acceptance_datetime_raw)],["Available",when(f.available_from,true)],
        ["Query cutoff",when(r.as_of,true)],["Time basis",label(r.time_basis)]]),
      exportButton([r],[r.ticker],[r.fiscal_year],[r.metric],"Export claim and graph"),
      evidenceGraph(item.graph),
      h("h3",{},"Supporting facts"),...facts,
      details("All source snapshots",pre(item.sources)),details("Identity and filing pointers",
        pre({issuer:item.company.evidence,filing:f.evidence,bundles:r.bundle_ids})),
      callout("Hashes check local consistency. Filing availability uses a conservative daily boundary."));
  } catch(error) { box.replaceChildren(callout(error.message,"warning")); }
}
