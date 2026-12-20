import { $,S,h,div,span,text,small,bold,tag,mono,svg,icon,button,link,select,field,deflist,
  card,blockTitle,title,empty,busy,callout,table,when,amount,notify,api,modal,inspect,exportButton,
  action,companies,current,yearList,basis,label } from "./ui.js";
import { analyst,experiments,factorView,settings,timeMachine } from "./research.js";

const routes = {overview:"Overview",compare:"Compare",factors:"Factors",evidence:"Filings",time:"Time Machine",
  analyst:"Ask analyst",experiments:"Experiments"};
const navigate = route => {
  if (location.hash === "#"+route) render();
  else location.hash=route;
};
const years = () => [...(current()?.years || [])].sort((a,b)=>b-a);
function windowSelect(key) {
  return select("Years to display",[1,3,5,10].map(n=>[n,n===1?"Single year":n+" years"]),S[key],
    n=>{S[key]=Number(n);render();});
}
function yearSelect(all=false) {
  const choices=all ? yearList() : years();
  if(!choices.includes(S.year)) S.year=choices[0];
  return select("Fiscal year", choices.map(y=>[y,"FY "+y]),S.year,v=>{S.year=+v;render();});
}
function choose(ticker,year) {
  S.ticker=ticker;
  S.year=year || years()[0];
  $("#modal").close();
  navigate("overview");
}
function asOf(){
  const date=h("input",{type:"datetime-local",step:1,value:new Date(S.date).toISOString().slice(0,19)});
  const original=date.value;
  const toggle=h("input",{type:"checkbox",checked:S.observed});
  const apply=button("Apply cutoff",()=>{
    if(!date.value || !date.validity.valid) return notify("Enter a valid date and time.");
    if(date.value!==original)S.date=new Date(date.value+"Z").toISOString();
    S.observed=toggle.checked;
    $("#modal").close();render();
  },"btn primary");
  modal("Information cutoff",field("As of · UTC",date),
    h("label",{class:"check"},toggle,"Require snapshots retrieved by this time"),
    callout("By default, current captures are filtered by filing availability. The stricter setting requires the original API snapshots to exist by the cutoff. Neither setting reconstructs missing history."),
    div("controls end",button("Use now",()=>{date.value=new Date().toISOString().slice(0,19);}),apply));
}
async function refresh(){
  S.catalog=await api("catalog");
  S.date ||= S.catalog.clock.slice(0,19)+"Z";
  if(!current()) S.ticker=companies()[0]?.ticker;
  S.year ||= years()[0];
  S.members=S.members.filter(t=>companies().some(c=>c.ticker===t));
  if(!S.members.length) S.members=companies().slice(0,10).map(c=>c.ticker);
  if(!Object.keys(S.factors).length) S.factors={...S.catalog.weights};
}
async function loadHistory(company,automatic=false,refreshSources=false) {
  const {ticker,cik}=company,request={ticker,cik,...basis()};
  const status=div("stack");
  status.setAttribute("aria-live","polite");
  const dialog=modal(ticker+" · Annual history",bold(company.name),small("CIK "+cik+" · Cutoff "+when(S.date,true)),status);
  const active=()=>dialog.open && status.isConnected;
  const reload=S.catalog.live && !S.observed && button("Refresh SEC history",
    e=>action(e.currentTarget,"Retrieving",()=>loadHistory(company,false,true)),"btn","reload");
  status.replaceChildren(busy(refreshSources?"Refreshing SEC filings and company facts…":"Checking annual coverage…"));
  try {
    const data=await api("coverage",{...request,refresh:refreshSources});
    if(!active())return;
    if(!data.years.length){
      status.replaceChildren(callout(data.reason,"warning"),div("controls",button("Search companies",search,"btn","search"),reload));
      return;
    }
    const options=data.years.map((year,i)=>[year,h("input",{type:"checkbox",checked:i<3})]);
    async function load(selected){
      if(!selected.length || selected.length>10)return notify("Select one to ten annual periods.");
      const log=div("stack"),step=div(""),bar=h("progress",{max:selected.length,value:0,"aria-label":"Filings checked"});
      status.replaceChildren(step,bar,log);
      const ready=[];
      let issues=false;
      for(const [i,year] of selected.entries()){
        if(!active())break;
        step.replaceChildren(busy("FY "+year+" · Checking filing "+(i+1)+" of "+selected.length));
        try{
          const row=await api("ensure",{...request,year});
          if(row.status==="unavailable") throw new Error(row.reason);
          const missing=Object.keys(row.missing);
          const ok=Object.values(row.checks).every(v=>v.status==="pass");
          const note=missing.length?"Missing "+missing.map(label).join(", "):ok?"Verified":"Check the filing reconciliation";
          log.append(div("spread",bold("FY "+year),small(row.status==="cached"?"Cached":"Saved"),tag(note,ok&&!missing.length?"good":"warn")));
          ready.push(year);
          issues ||= !ok || !!missing.length;
        }catch(err){
          issues=true;
          log.append(callout("FY "+year+" · "+err.message,"warning"));
        }
        bar.value=i+1;
      }
      if(ready.length){
        await refresh();
        if(!S.members.includes(ticker)&&S.members.length<20) S.members.push(ticker);
      }
      if(!active())return;
      const open=()=>choose(ticker,Math.max(...ready));
      if(!issues && ready.length)return open();
      step.replaceChildren(bold(ready.length+" of "+selected.length+" fiscal years available"));
      status.append(div("controls end",button("Choose years",pick),ready.length?button("Open statements",open,"btn primary"):button("Search companies",search)));
    }
    function pick(){
      const checks=options.map(([year,box])=>h("label",{class:"check list-row"},box,bold("FY "+year),
        small(company.years?.includes(year)?"In workspace":"Check filing")));
      status.replaceChildren(small("Candidate periods from SEC companyfacts · "+when(data.retrieved_at,true)),
        div("list",checks),small("Choose up to ten years. Each filing is checked at the selected cutoff."),
        div("controls",button("Load selected years",e=>action(e.currentTarget,"Checking",()=>load(options.filter(([,box])=>box.checked).map(([year])=>year))),"btn primary","add"),reload));
    }
    if(automatic)await load(data.years.slice(0,3));else pick();
  }catch(e){
    if(active())status.replaceChildren(callout(e.message,"warning"),button("Search companies",search,"btn","search"));
  }
}
function search(){
  const input=h("input",{placeholder:"Company name, ticker or CIK",type:"search","aria-label":"Find company",autocomplete:"off"});
  const matches=div("list");
  const hint=div("muted");
  let serial=0;
  async function update(refresh=false,openFirst=false){
    const q=input.value.trim().toLowerCase(),id=++serial;
    const digits=q.match(/^(?:cik[\s:#-]*)?([0-9]{1,10})$/i)?.[1]?.padStart(10,"0");
    const exact=c=>c.ticker.toLowerCase()===q || c.cik===digits;
    const loaded=companies().filter(c=>exact(c)||(c.name+" "+c.ticker).toLowerCase().includes(q))
      .sort((a,b)=>Number(exact(b))-Number(exact(a)));
    const results=loaded.slice(0,20).map(c=>button([span("ticker",c.ticker),span("expand",c.name),
      small(c.years.length+" FY"),icon("next",15)],()=>choose(c.ticker),"list-row"));
    matches.replaceChildren(...results);
    hint.textContent=q?"Searching directory…":"Companies in this workspace";
    if(!q && !refresh) return;
    if(openFirst && !digits && loaded.some(exact)) return choose(loaded[0].ticker);
    try {
      const data=await api("search",{query:q,refresh,...basis()});
      if(id!==serial || !input.isConnected || !$("#modal").open) return;
      const others=data.matches.filter(m=>!loaded.some(l=>l.ticker===m.ticker));
      const exactMatches=data.matches.filter(exact);
      if(openFirst && exactMatches.length===1){
        const item=exactMatches[0];
        return loaded.some(c=>c.ticker===item.ticker)?choose(item.ticker):loadHistory(item,true);
      }
      if(others.length) matches.append(span("caption subhead","SEC ticker directory"));
      for(const c of others) matches.append(button([span("ticker",c.ticker),span("expand",c.name),small(c.cik),icon("add")],
        ()=>loadHistory(c,true),"list-row"));
      hint.textContent=data.source?"Directory captured "+when(data.source.retrieved_at)+". Select a new company to load up to three recent annual filings.":data.reason||"No SEC directory is available yet.";
      if(!matches.childElementCount) matches.append(text("No matching company found."));
      if(openFirst && matches.querySelectorAll("button").length===1) matches.querySelector("button")?.click();
    } catch(e){ if(id===serial)hint.textContent=e.message; }
  }
  let timer;
  input.oninput=()=>{
    ++serial;
    clearTimeout(timer);
    matches.replaceChildren();
    timer=setTimeout(()=>update(),220);
  };
  input.onkeydown=e=>{
    if(e.key!=="Enter" || e.isComposing) return;
    e.preventDefault();
    clearTimeout(timer);
    update(false,true);
  };
  modal("Find a company",input,hint,matches,div("controls",
    S.catalog.live && !S.observed && button("Refresh SEC directory",e=>action(e.currentTarget,"Retrieving",()=>update(true)),"btn","reload"),
    !S.observed && button("Add a filing",()=>addFiling(input.value.trim().toUpperCase()),"btn","add")));
  input.focus(); update();
}
function addFiling(symbol=S.ticker||""){
  const ticker=h("input",{type:"text",value:symbol,placeholder:"Ticker",maxlength:15,autocomplete:"off"});
  const year=h("input",{type:"number",min:1900,max:9998,value:S.year||new Date().getUTCFullYear()-1});
  const mode=select("Source",[["derive","Reselect from captured SEC responses"],["capture","Retrieve from SEC EDGAR"]],
    companies().some(c=>c.ticker===symbol)?"derive":"capture");
  const hint=div("stack");
  const status=div("");
  const submit=button("Ingest filing",e=>action(e.currentTarget,"Validating",async()=>{
    status.replaceChildren();
    const name=ticker.value.trim().toUpperCase();
    try {
      const item=await api("ingest",{ticker:name,year:+year.value,as_of:S.date,mode:mode.value});
      await refresh();
      if(!S.members.includes(name) && S.members.length<20) S.members.push(name);
      choose(name,item.period.fiscal_year);
      notify(item.status==="duplicate"?"Already in the database.":item.facts_added+" facts added with source evidence.");
    }catch(err) { status.replaceChildren(callout(err.message,"warning")); }
  }),"btn primary","add");
  function explain(){
    const live=mode.value==="capture";
    submit.disabled=live&&!S.catalog.live;
    hint.replaceChildren(live?callout(S.catalog.live?
      "Uses the server’s SEC contact and rate-limited client. Only original annual US-GAAP filings with all required facts are supported.":
      "Live capture is off. Set SEC_USER_AGENT when starting the server to enable SEC access.","warning"):
      callout("Uses the most recent stored SEC responses for this ticker. Historical submissions outside the capture require a live request."));
  }
  mode.onchange=explain; explain();
  modal("Add annual filing",div("pair",field("Ticker",ticker),field("Fiscal year",year)),field("Source",mode),
    small("Filing cutoff  ·  "+when(S.date,true)),hint,status,div("controls end",submit));
}
const companyCount=n=>n+(n===1?" company":" companies");
function shell(){
  const nav=(keys)=>keys.map(key=>h("a",{href:"#"+key,class:"nav-item"+(S.route===key?" active":""),
    "aria-current":S.route===key?"page":null,onclick:()=>document.body.classList.remove("menu-open")},icon(key),routes[key]));
  $("#nav").replaceChildren(span("group","Research"),...nav(["overview","compare","time","factors","evidence"]),
    span("group","Workbench"),...nav(["analyst","experiments"]));
  $("#rail-end").replaceChildren(button([icon("settings"),"Model settings"],()=>settings(render),"nav-item"),
    div("db-info",div("inline",span("light"),"Local DuckDB"),small(companyCount(companies().length)+" · "+S.catalog.bundles+(S.catalog.bundles===1?" bundle":" bundles"))));
  const menu=button(icon("menu",22),()=>{
    document.body.classList.toggle("menu-open");
    menu.setAttribute("aria-expanded",document.body.classList.contains("menu-open"));
  },"icon-btn mobile");
  menu.setAttribute("aria-label","Toggle navigation");
  menu.setAttribute("aria-controls","rail");
  $("#toolbar").replaceChildren(menu,button([icon("search"),"Search companies",h("kbd",{},"/")],search,"search"),
    div("controls",button([icon("calendar",16),span("",(S.observed?"Observed by ":"As of ")+when(S.date)),icon("down",14)],asOf,"cutoff"),
      !S.observed && button("Add filing",()=>addFiling(),"btn primary","add")));
}
const tableCell = r => r ? button(amount(r.result),()=>inspect(r),"number-btn") : span("muted","—");
const findRow=(rows,m,y=S.year,t=S.ticker)=>rows.find(r=>r.metric===m&&r.fiscal_year===y&&r.ticker===t);
const warnings = result => result.missing.length ? callout("No eligible observation for "+
  result.missing.map(x=>x.ticker+" FY"+x.fiscal_year+(x.metric?" "+label(x.metric):"")).join(", ")+".","warning"):null;
const timeNote = ()=>div("footnote",icon("time",15),S.observed?
  "Only snapshots retrieved by "+when(S.date,true)+" are eligible.":
  "Current SEC snapshots filtered by filing availability. Historical API vintages are not reconstructed.");

function chart(rows,periods,metric) {
  const overlay=metric==="revenue"?"net_income":null;
  const metrics=overlay?[metric,overlay]:[metric];
  const plotted=rows.filter(r=>metrics.includes(r.metric));
  if(!plotted.length) return empty("No observations","Change the metric or filing cutoff.");
  const unit=plotted[0].result.unit;
  const values=plotted.map(r=>Number(r.result.value));
  const hi=Math.max(...values,0),lo=Math.min(...values,0);
  const rawStep=(hi-lo||1)/4, magnitude=10**Math.floor(Math.log10(rawStep));
  const step=[1,1.5,2,2.5,3,4,5,6,8,10].find(n=>n*magnitude>=rawStep)*magnitude;
  const min=Math.floor(lo/step)*step,max=Math.ceil(hi/step)*step||(!lo?step:0);
  const W=610,H=244,left=64,right=6,top=17,bottom=H-31,slot=(W-left-right)/periods.length;
  const width=Math.min(42,slot/(metrics.length+1.25));
  const y=n=>top+(max-n)*(bottom-top)/(max-min);
  const graph=svg("svg",{viewBox:"0 0 "+W+" "+H,role:"img","aria-label":metrics.map(label).join(" and ")+" by fiscal year. See the statement table for exact amounts."});
  for(let i=0;i<=Math.round((max-min)/step);i++){
    const n=min+i*step;
    const val=amount({value:n,unit},true).replace(/\.00(?=\D|$)/,"");
    graph.append(svg("line",{x1:left,y1:y(n),x2:W-right,y2:y(n),class:n===0?"axis":"gridline"}),
      svg("text",{x:left-12,y:y(n)+4,"text-anchor":"end"},val));
  }
  periods.forEach((fy,i)=>{
    const x=left+slot*(i+.5);
    graph.append(svg("text",{x,y:H-6,"text-anchor":"middle",class:"xlabel"},"FY "+fy));
    metrics.forEach((m,j)=>{
      const row=findRow(rows,m,fy);
      if(!row)return;
      const value=Number(row.result.value),edge=y(value);
      const pos=x-width/2+(j-(metrics.length-1)/2)*(width+6);
      const bar=svg("rect",{x:pos,y:Math.min(y(0),edge),width,height:Math.abs(y(0)-edge),rx:4,
        class:"bar series"+j},svg("title",{},label(m)+" · FY"+fy+" · "+amount(row.result)));
      bar.addEventListener("click",()=>inspect(row));
      graph.append(bar);
    });
  });
  return div("chart",div("legend",...metrics.map((m,i)=>span("inline",span("swatch series"+i),label(m)))),graph);
}
function filingCard(item,checks){
  const verified=checks&&Object.values(checks).every(c=>c.status==="pass");
  return card(blockTitle("Filing record",verified?tag([icon("shield",14),"Verified"],"good"):tag("Review","warn")),
    div("record",deflist([["Form","10-K"],["Fiscal year end",when(item.period.end)],["Filed",when(item.filed)],
      ["Available from",when(item.available_from,true)],["Accession",mono(item.accession)]]),
      div("record-actions",link("Original 10-K",item.filing_url),button("Inspect evidence",()=>inspect(item),"link","layers"))));
}
async function overview(main){
  const fy=yearSelect();
  const company=current();
  const range=years().filter(y=>y<=S.year).slice(0,S.historyYears);
  main.replaceChildren(div("page-title",div("company",span("company-mark",icon("layers",24)),
    div("",div("inline",h("h1",{},company.name),tag(company.ticker,"symbol")),
      div("muted","CIK "+company.cik+"   ·   Annual statements"))),
    div("controls",fy,button("Load history",()=>loadHistory(company),"btn","calendar"),button("Ask analyst",()=>navigate("analyst"),"btn","analyst"))),busy());
  const result=await api("panel",{tickers:[company.ticker],years:range,...basis()});
  main.lastChild.remove();
  const {rows}=result;
  const anchor=findRow(rows,"revenue");
  if(!anchor) {
    main.append(empty("Filing unavailable","No eligible FY"+S.year+" evidence at this information cutoff.",
      button("Change cutoff",asOf,"btn","calendar")),timeNote());return;
  }
  const growth=findRow(rows,"revenue_growth");
  const summary=div("stats",...["revenue","net_income","net_profit_margin","operating_cash_flow"].map(m=>{
    const row=findRow(rows,m);
    const up=growth&&Number(growth.result.value)>=0;
    return h("button",{class:"stat card",onclick:()=>row&&inspect(row),disabled:!row},
      div("spread",span("stat-name",label(m)),icon("next",14)),
      div("large",amount(row?.result,true)),
      m==="revenue"&&growth ? div("inline",tag((up?"+":"")+amount(growth.result),up?"good":"warn"),small("YoY")):
      small(m==="net_profit_margin"?"Net income / revenue":row?row.facts[m].unit+" · FY "+S.year:"Unavailable"));
  }));
  const periods=range.slice().reverse();
  const graph=div("");
  const plot=m=>{S.metric=m;graph.replaceChildren(chart(rows,periods,m));};
  const selectMetric=select("Chart metric",S.catalog.metrics.map(m=>[m,m==="revenue"?"Revenue & income":label(m)]),S.metric,plot);
  plot(S.metric);
  const chartCard=card(blockTitle("Annual trend",windowSelect("historyYears"),selectMetric),graph);
  const report=card(blockTitle("Annual statements",small(anchor.result.unit+" · Base units"),exportButton(rows,[company.ticker],range,S.catalog.metrics)),
    table(["Metric",...range.map(y=>"FY "+y)],S.catalog.metrics.map(m=>[label(m),...range.map(y=>tableCell(findRow(rows,m,y)))]),"numeric"));
  main.append(summary,div("overview-pair",chartCard,filingCard(anchor,result.verification?.checks)),report);
  if(result.missing.length)main.append(warnings(result));
  main.append(timeNote());
}
function universe(){
  const buttonEl=button(companyCount(S.members.length),()=>{
    const choices=companies().map(c=>[c,h("input",{type:"checkbox",checked:S.members.includes(c.ticker)})]);
    modal("Research universe",div("list",...choices.map(([c,input])=>h("label",{class:"check list-row"},input,bold(c.ticker),c.name))),
      small("Choose up to 20 tickers. This is a user-selected universe."),
      button("Apply selection",()=>{
        const ticks=choices.filter(([,input])=>input.checked).map(([c])=>c.ticker);
        if(!ticks.length||ticks.length>20) return notify("Choose 1–20 companies.");
        S.members=ticks;$("#modal").close();render();
      },"btn primary"));
  },"btn","layers");
  return [buttonEl,yearSelect(true)];
}
async function comparison(main){
  main.replaceChildren(title("Compare companies","Each company uses its own fiscal calendar.",...universe(),windowSelect("compareYears")),busy());
  const periods=yearList().filter(y=>y<=S.year).slice(0,S.compareYears);
  const result=await api("panel",{tickers:S.members,years:periods,...basis()});
  main.lastChild.remove();
  const rows=result.rows;
  if(!rows.length){main.append(empty("No available figures","Change the cutoff, companies or fiscal year."),timeNote());return;}
  const chartBox=div("comparison-bars");
  function paint(metric){
    S.metric=metric;
    const selected=rows.filter(r=>r.metric===metric && r.fiscal_year===S.year);
    if(periods.length>1) {
      chartBox.replaceChildren(table(["Company",...periods.map(y=>"FY "+y)],S.members.map(t=>[bold(t),...periods.map(y=>{
        const r=findRow(rows,metric,y,t);
        return r?div("stack",tableCell(r),small(when(r.period.end))):span("muted","—");
      })]),"numeric"),small("Fiscal year ends are shown under each amount. Select a value for evidence."));
      return;
    }
    const max=Math.max(...selected.map(r=>Math.abs(Number(r.result.value))),1);
    chartBox.replaceChildren(...selected.map(r=>{
      const meter=h("meter",{min:0,max,value:Math.abs(Number(r.result.value))});
      return button([bold(r.ticker),meter,span("number",amount(r.result,true))],()=>inspect(r),"bar-row");
    }));
    if(!selected.length)chartBox.append(text("This metric is unavailable."));
    else chartBox.append(small("Bar length represents magnitude. Select a row to inspect its signed value."));
  }
  paint(S.metric);
  main.append(card(blockTitle("Metric comparison",select("Comparison metric",S.catalog.metrics.map(m=>[m,label(m)]),S.metric,paint)),chartBox),
    card(blockTitle("Financial statements",small("FY "+S.year),exportButton(rows,S.members,periods,S.catalog.metrics)),
      table(["Metric",...S.members],[
        ["Period end",...S.members.map(t=>{
          const row=findRow(rows,"revenue",S.year,t);
          return row?link(when(row.period.end),row.filing_url):"—";
        })],
        ...S.catalog.metrics.map(m=>[label(m),...S.members.map(t=>tableCell(findRow(rows,m,S.year,t)))])],"numeric")));
  if(result.missing.length)main.append(warnings(result));
  main.append(timeNote());
}
async function filings(main){
  const fy=yearSelect();
  main.replaceChildren(title("Filings","Inspect original 10-Ks and SEC-extracted evidence.",
    select("Company",companies().map(c=>[c.ticker,c.ticker]),S.ticker,v=>{S.ticker=v;S.year=years()[0];render();}),fy),busy());
  const result=await api("panel",{tickers:[S.ticker],years:[S.year],...basis()});
  main.lastChild.remove();
  if(!result.rows.length){main.append(empty("No eligible filing","Change the fiscal year or cutoff."),timeNote());return;}
  const row=result.rows[0];
  main.append(div("pair",filingCard(row,result.verification.checks),card(blockTitle("Verification checks"),
    div("padded",...Object.entries(result.verification.checks).map(([k,v])=>div("check-line",label(k),tag(label(v.status),v.status==="pass"?"good":"warn")))))),
    card(blockTitle("Supporting disclosures",tag(row.ticker)),table(["Metric","Reported or calculated","Source","Inspect"],
    result.rows.map(r=>[label(r.metric),amount(r.result),r.result.formula?mono(r.result.formula):mono(r.facts[r.metric].concept),
      button("Inspect",()=>inspect(r),"link","link")]))),timeNote());
}
async function render(){
  const epoch=++S.epoch;
  S.route=Object.hasOwn(routes,location.hash.slice(1)) ? location.hash.slice(1):"overview";
  if(S.route!=="time")S.showEvents=false;
  shell();
  const view=div("view");
  $("#content").replaceChildren(view);
  document.title=routes[S.route]+" · Filivra";
  try{
    if(!current()&&!["analyst","experiments"].includes(S.route)) {
      view.append(empty("Find your first company","Search SEC by name, ticker or CIK to load recent US-GAAP annual filings.",
        button("Search companies",search,"btn primary","search")));
      return;
    }
    if(S.route==="overview") await overview(view);
    if(S.route==="compare") await comparison(view);
    if(S.route==="evidence") await filings(view);
    if(S.route==="time"){
      const ticker=select("Company",companies().map(c=>[c.ticker,c.ticker]),S.ticker,v=>{
        S.ticker=v;S.year=years()[0];S.showEvents=false;render();
      });
      const controls=[ticker,yearSelect(),windowSelect("historyYears")];
      const periods=years().filter(y=>y<=S.year).slice(0,S.historyYears);
      await timeMachine(view,periods,controls,asOf,render);
    }
    if(S.route==="factors") await factorView(view,universe(),render,timeNote());
    if(S.route==="analyst") await analyst(view,render);
    if(S.route==="experiments") await experiments(view,render);
  } catch(e){
    if(epoch===S.epoch)view.replaceChildren(empty("Unable to load this view",e.message,button("Try again",render,"btn","reload")));
  }
}
window.addEventListener("hashchange",render);
document.addEventListener("keydown",e=>{
  if(e.key==="Escape")document.body.classList.remove("menu-open");
  if(e.key==="/"&&!$("dialog[open]")&&!["INPUT","SELECT","TEXTAREA"].includes(e.target.tagName)){
    e.preventDefault();search();
  }
});
document.addEventListener("click",e=>{
  if(!e.target.closest("#rail,.mobile"))document.body.classList.remove("menu-open");
});
refresh().then(render).catch(e=>$("#content").replaceChildren(empty("Local database unavailable",e.message,
  button("Reload",()=>location.reload()))));
