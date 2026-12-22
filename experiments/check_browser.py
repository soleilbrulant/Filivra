"""Exercise the real loopback workbench using a temporary headless Chromium profile."""

import argparse
import os
import re
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from financial_evidence_engine.dashboard import STATIC, Handler
from financial_evidence_engine.portable import restore_workspace
from financial_evidence_engine.workspace import Workspace

SEED = Path(__file__).parent / "research-v1" / "annual-report.zip"
PIN = "28e5ab539df70cbdab959dd10ead265d459e09f95587403b86baf39e50d68c30"

# The same-origin test module drives the real DOM. It intercepts the download at
# the object URL so the identical bytes can be selected without a native picker.
STEPS = r"""
const $=s=>document.querySelector(s);
const has=s=>$("#content").textContent.includes(s);
const byText=(s,root=document)=>[...root.querySelectorAll("button")]
  .find(b=>b.textContent.includes(s));
const must=(p,id)=>{if(!p)throw Error(id);};
const click=(s,root)=>{const b=byText(s,root);must(b&&!b.disabled,s);b.click();};
const wait=async (name,f)=>{
  for(let i=0;i<800;i++){
    if(f())return;
    await new Promise(r=>setTimeout(r,25));
  }
  throw Error("timeout "+name);
};
let done=[],zip;
const openURL=URL.createObjectURL.bind(URL);
URL.createObjectURL=blob=>{zip=blob;return openURL(blob);};
document.addEventListener("click",e=>{
  if(e.target.closest("a[download]"))e.preventDefault();
});
const modal=$("#modal"),drawer=$("#drawer");
const input=(el,v)=>{el.value=v;el.dispatchEvent(new Event("input",{bubbles:true}));};
const verifyWidth=()=>must(document.documentElement.scrollWidth<=innerWidth,"overflow");
try{
  await wait("workspace",()=>has("Annual trend"));
  click("As of ");
  input($("input[type=datetime-local]"),"2025-06-01T00:00:00");
  click("Apply cutoff",modal);
  await wait("cutoff",()=>has("Annual trend"));
  click("Search companies");
  input($("input[type=search]"),"320193");
  await wait("cached directory",()=>modal.textContent.includes("Directory captured"));
  click("AAPL",modal);
  await wait("issuer",()=>has("0000320193-24-000123"));
  done.push("directory");
  click("Load history");
  await wait("years",()=>byText("Load selected years",modal));
  const checks=[...modal.querySelectorAll("label.check")];
  for(const label of checks){
    label.querySelector("input").checked=/FY 202[23]/.test(label.textContent);
  }
  click("Load selected years",modal);
  await wait("prior years",()=>!modal.open||byText("Open statements",modal));
  if(modal.open)click("Open statements",modal);
  await wait("annual series",()=>has("FY 2022")&&has("Annual trend"));
  done.push("history");
  click("Ask analyst",$("#content"));
  await wait("research",()=>byText("Build report"));
  click("Build report");
  input($("[aria-label='Report tickers']"),"AAPL, MSFT, GOOGL");
  input($("[aria-label='Fiscal years']"),"2023, 2024");
  [...modal.querySelectorAll("label.check")].at(-1).querySelector("input").checked=true;
  click("Use report plan",modal);
  await wait("plan",()=>!modal.open&&$("textarea").value.includes("fee-composition-v2"));
  click("Preview plan");
  await wait("preview",()=>has("Validated plan")&&has("percentage_points"));
  click("Run research");
  await wait("execution",()=>has("Historical reproduction passed"));
  must(has("$42,624,000,000")&&has("4.60 pp")&&has("-1.33 pp"),"amounts");
  must(has("Filing checks · 6 accessions")&&!byText("New run with"),"checks");
  verifyWidth();
  done.push("report");
  click("Change in net profit margin");
  must(has("current percent")&&has("4.5970223645254812"),"intermediate");
  click("GOOGL FY2024");
  must(drawer.open,"graph");
  click("0001652044-25-000014",drawer);
  must(drawer.textContent.includes("Original 10-K"),"filing");
  must(drawer.querySelector("a").href.startsWith("https://www.sec.gov/Archives/"),"url");
  click("SEC company facts",drawer);
  must(drawer.textContent.includes("sha256"),"digest");
  drawer.close();
  done.push("filing");
  click("Download execution");
  must(zip?.type==="application/zip"&&zip.size>0,"export");
  const picker=$("input[type=file]"),dt=new DataTransfer();
  dt.items.add(new File([zip],"transfer.zip",{type:"application/zip"}));
  picker.files=dt.files;picker.dispatchEvent(new Event("change",{bubbles:true}));
  const panel=picker.closest("section");
  click("Reproduce offline",panel);
  await wait("transfer",()=>panel.textContent.includes("Historical reproduction passed"));
  must(panel.textContent.includes("4.60 pp"),"replayed");
  click("Revalidate against workspace",panel);
  await wait("current",()=>panel.textContent.includes("Current evidence · Unchanged"));
  done.push("transfer");
  verifyWidth();
  const ask=async (q,test)=>{
    input($("textarea"),q);click("Run research");
    await wait("language",()=>byText("Run research")&&test());
  };
  // Restrict checks to the active answer. The import pane still holds the
  // six-filing report and the recent-questions list can contain older prompts.
  const composer=$(".composer"),active=composer.closest("section").parentElement;
  const contains=(el,s)=>el.textContent.includes(s);
  const send=async q=>{
    input($("textarea"),q);click("Ask analyst",composer);
    await wait("analyst",()=>byText("Ask analyst",composer)&&
      active.querySelector(".question")?.textContent===q);
    return active.querySelector(".answer").textContent;
  };
  const difference="How much higher was Apple FY2024 revenue compared to Microsoft?";
  const pairs="Compare Apple FY2023 revenue and Microsoft FY2024 revenue.";
  const premise="What was Apple FY2024 net loss?";
  const apple23=["AAPL",2023,"0000320193-23-000106","$383,285,000,000"];
  const apple24=["AAPL",2024,"0000320193-24-000123","$391,035,000,000"];
  const msft24=["MSFT",2024,"0000950170-24-087843","$245,122,000,000"];
  const citations=expected=>{
    const rows=active.querySelectorAll("button.list-row");
    must(rows.length===expected.length&&expected.every(([symbol,year,id,value],i)=>
      [symbol,"FY"+year,id,value].every(s=>contains(rows[i],s))),"exact scope");
  };
  const inspectPair=(view,q,expected)=>{
    const detail=title=>[...view.querySelectorAll("details")].find(d=>
      d.querySelector("summary").textContent===title);
    const read=d=>[...d.querySelectorAll("pre")].map(el=>JSON.parse(el.textContent));
    const [request,plan]=read(detail("Request and validated plan"));
    const [checks,,observations]=read(detail("Verification and exclusions"));
    const intent=request.intent;
    must(request.original===q&&plan.version==="fee-composition-v3","original intent");
    must(intent.operation===(q===difference?"absolute_difference":"report")&&
      intent.unit==="USD"&&intent.premise===(q===difference?"higher":null),"operation");
    must(checks.scope_check==="matched_grammar"&&checks.output==="computed"&&
      ["claims","temporal","evidence_integrity"].every(k=>checks[k]==="pass"),"proof");
    must(observations.length===2&&intent.operands.length===2&&
      !byText("New run with",view),"pair count");
    const summary=view.querySelector("table");
    must(contains(summary,"Operand scope"),"pair summary");
    const values=[...summary.tBodies[0].rows].map(r=>r.cells[1].textContent);
    const amounts=q===difference?["$145,913,000,000"]:expected.map(row=>row[3]);
    must(JSON.stringify(values)===JSON.stringify(amounts),"paired amounts");
    for(const [i,[symbol,year,id]] of expected.entries()){
      const operand=intent.operands[i];
      must(operand.ticker===symbol&&operand.year===year&&operand.metric==="revenue"&&
        observations.some(o=>o.accession===id&&!o.exclusions.length),"operand");
      click(symbol+" FY"+year+" · Revenue",view);
      must(drawer.open&&contains(drawer,"Preserved evidence"),"preserved claim");
      click(id,drawer);
      must(drawer.querySelector("a").href.includes(id.replaceAll("-","")),"accession");
      click("SEC company facts",drawer);
      must(contains(drawer,"sha256"),"fact digest");
      drawer.close();
    }
    verifyWidth();
  };
  const delta=await send(difference);
  must(delta.includes("145913000000 USD")&&!delta.includes("highest"),"delta");
  citations([apple24,msft24]);
  click("Replay tools",active);
  await wait("comparison replay",()=>contains(active,"Answer · Pass"));
  const previous=zip;
  click("Download execution",active);
  await wait("comparison download",()=>zip!==previous&&zip?.type==="application/zip");
  const imported=new DataTransfer();
  imported.items.add(new File([zip],"comparison.zip",{type:"application/zip"}));
  picker.files=imported.files;picker.dispatchEvent(new Event("change",{bubbles:true}));
  click("Reproduce offline",panel);
  await wait("comparison import",()=>contains(panel,"Historical reproduction passed"));
  inspectPair(panel,difference,[apple24,msft24]);
  click("Revalidate against workspace",panel);
  await wait("comparison current",()=>contains(panel,"Current evidence · Unchanged"));
  await ask(difference,()=>contains(active,"Historical reproduction passed"));
  inspectPair(active,difference,[apple24,msft24]);
  done.push("difference");
  const scoped=await send(pairs);
  must(scoped.includes("383285000000 USD")&&scoped.includes("245122000000 USD")&&
    !/AAPL FY2024|MSFT FY2023/.test(scoped),"paired amounts");
  citations([apple23,msft24]);
  await ask(pairs,()=>contains(active,"Historical reproduction passed"));
  inspectPair(active,pairs,[apple23,msft24]);
  click("Revalidate against workspace",active);
  await wait("pairs current",()=>contains(active,"Current evidence · Unchanged"));
  done.push("pairs");
  const reason=await send(premise);
  must(reason.includes("Abstained")&&reason.includes("signed net income")&&
    !active.querySelector("button.list-row"),"premise refusal");
  await ask(premise,()=>contains(active,"assumes a financial sign")&&
    !active.querySelector(".answer"));
  must(contains(active,"signed net income")&&!byText("Download execution",active),"loss");
  done.push("premise");
  for(const [question,reason] of [
    ["Compare Apple and Microsoft FY2024 revenue in 2023 dollars.","price index"],
    ["How much revenue did Microsoft generate for Apple in FY2024?","attribution"]
  ]){
    const refused=await send(question);
    must(refused.includes("Abstained")&&refused.includes(reason)&&
      !active.querySelector("button.list-row"),"analyst "+reason);
    await ask(question,()=>contains(active,reason)&&!active.querySelector(".answer"));
    must(!byText("Download execution",active),"unsupported "+reason);
  }
  done.push("price-basis","attribution");
  const filter="Screen $AAPL, $MSFT, $GOOGL for FY2024 revenue growth >= 10% "+
    "and net margin > 30% in USD";
  await ask(filter,()=>has("MSFTIncluded")&&has("AAPLExcluded")&&has("GOOGLExcluded"));
  done.push("screen");
  await ask("Show total assets for $NVDA in FY2024 using USD",()=>has("Result withheld"));
  must(has("Missing evidence"),"missing");
  await ask("Show FY2024 earnings per share for $AAPL in USD",()=>has("Unsupported question"));
  done.push("refusal");
  click("As of ");
  input($("input[type=datetime-local]"),"2025-02-06T04:59:59");
  click("Apply cutoff",modal);
  await wait("historical cutoff",()=>byText("Run research"));
  await ask(filter,()=>has("Filing after cutoff"));
  must(has("Result withheld")&&!has("MSFTIncluded"),"partial");
  done.push("cutoff");
  document.body.dataset.check="ok "+done.join(" ");
}catch(e){
  document.body.dataset.check="failed "+done.join(" ")+" "+e.message.slice(0,60);
}
"""


class Review(Handler):
    def do_GET(self):
        if self._origin() and self.path == "/":
            page = (
                (STATIC / "index.html")
                .read_text()
                .replace("</body>", '<script type="module" src="/qa.js"></script></body>')
            )
            return self._send(200, page.encode(), "text/html")
        if self._origin() and self.path == "/qa.js":
            return self._send(200, STEPS.encode(), "text/javascript")
        return super().do_GET()


class ObservedWorkspace(Workspace):
    def _client(self):
        raise AssertionError("Browser check may only use preserved evidence")

    def dispatch(self, route, body):
        self.routes.append(route)
        return super().dispatch(route, body)

    def ensure(self, **params):
        result = super().ensure(**params)
        self.visits.append((params["year"], result["status"]))
        return result


def run(browser, width):
    if os.getenv("SEC_USER_AGENT"):
        raise SystemExit("Run with SEC_USER_AGENT unset")
    if not browser.is_absolute() or not browser.is_file():
        raise SystemExit("Provide the absolute path to your installed Chromium executable")
    with (
        tempfile.TemporaryDirectory(prefix="fee-browser-") as tmp,
        ThreadingHTTPServer(("127.0.0.1", 0), Review) as server,
    ):
        base = Path(tmp) / "seed"
        db = restore_workspace(SEED, base, expected_sha256=PIN)
        workspace = ObservedWorkspace(db, base)
        workspace.visits = []
        workspace.routes = []
        server.workspace = workspace
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            args = [
                str(browser),
                "--headless",
                "--no-first-run",
                "--no-default-browser-check",
                "--no-proxy-server",
                "--use-mock-keychain",
                "--password-store=basic",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--disable-extensions",
                "--disable-breakpad",
                "--disable-gpu",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
                "--user-data-dir=" + tmp + "/profile",
                f"--window-size={width},1000",
                "--virtual-time-budget=60000",
                "--dump-dom",
                f"http://127.0.0.1:{server.server_port}/",
            ]
            response = subprocess.run(
                args,
                cwd=tmp,
                env={"HOME": tmp, "TMPDIR": tmp, "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
                capture_output=True,
                timeout=90,
                check=True,
            )
            status = re.search(r'data-check="([^"]+)"', response.stdout.decode())
            result = status[1] if status else "no browser completion marker"
            print("Local Chromium", width, result, workspace.visits)
            if not result.startswith("ok ") or sorted(workspace.visits) != [
                (2022, "inserted"),
                (2023, "cached"),
            ]:
                raise SystemExit(1)
        except subprocess.TimeoutExpired as exc:
            print("Browser timed out after requests", workspace.routes)
            raise SystemExit(1) from exc
        finally:
            server.shutdown()
            worker.join()
            workspace.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", type=Path, required=True)
    parser.add_argument("--width", type=int, default=1440)
    args = parser.parse_args()
    run(args.chrome, args.width)
