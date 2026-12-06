const dns = require("node:dns").promises;
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const fs = require("node:fs");
const modulePath = process.env.SMOKE_TEST_PLAYWRIGHT_MODULE || path.resolve(__dirname, "../../frontend/node_modules/playwright");
const { chromium } = require(modulePath);

function ipv4Number(ip) {
  return ip.split(".").reduce((n, part) => ((n << 8) | Number(part)) >>> 0, 0) >>> 0;
}
function inV4(ip, base, bits) {
  const mask = bits === 0 ? 0 : (0xffffffff << (32 - bits)) >>> 0;
  return (ipv4Number(ip) & mask) === (ipv4Number(base) & mask);
}
function isPublicAddress(ip) {
  const version = net.isIP(ip);
  if (version === 4) {
    const blocked = [
      ["0.0.0.0",8],["10.0.0.0",8],["100.64.0.0",10],["127.0.0.0",8],
      ["169.254.0.0",16],["172.16.0.0",12],["192.0.0.0",24],["192.0.2.0",24],
      ["192.168.0.0",16],["198.18.0.0",15],["198.51.100.0",24],
      ["203.0.113.0",24],["224.0.0.0",4],["240.0.0.0",4]
    ];
    return !blocked.some(([base,bits]) => inV4(ip,base,bits));
  }
  if (version === 6) {
    const value = ip.toLowerCase();
    if (value.startsWith("::ffff:")) {
      const mapped = value.slice(7);
      if (net.isIP(mapped) === 4) return isPublicAddress(mapped);
    }
    return !(value === "::" || value === "::1" || value.startsWith("fc") || value.startsWith("fd") || value.startsWith("fe8") || value.startsWith("fe9") || value.startsWith("fea") || value.startsWith("feb") || value.startsWith("ff"));
  }
  return false;
}
async function safeUrl(raw) {
  const u = new URL(raw);
  if (!["http:","https:"].includes(u.protocol)) return false;
  const host = u.hostname.replace(/^\[|\]$/g,"");
  if (process.env.SMOKE_TEST_ALLOW_LOCALHOST === "1" && ["localhost","127.0.0.1","::1"].includes(host)) return true;
  let addresses;
  if (net.isIP(host)) addresses = [host];
  else addresses = (await dns.lookup(host,{all:true,verbatim:true})).map(x=>x.address);
  return addresses.length > 0 && addresses.every(isPublicAddress);
}
async function main() {
  const input = JSON.parse(process.argv[2]);
  const target = input.target;
  if (!(await safeUrl(target))) throw new Error("Target resolved to a private or unsupported network address.");
  const browserPath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE;
  const launch = { headless: true };
  if (browserPath && fs.existsSync(browserPath)) {
    launch.executablePath = browserPath;
  } else if (!fs.existsSync(chromium.executablePath())) {
    const cache = path.join(os.homedir(), ".cache", "ms-playwright");
    const candidates = [];
    if (fs.existsSync(cache)) {
      for (const dir of fs.readdirSync(cache).filter(x => x.startsWith("chromium-"))) {
        for (const rel of ["chrome-linux64/chrome","chrome-linux/chrome","chrome-win/chrome.exe"]) {
          const candidate = path.join(cache,dir,rel);
          if (fs.existsSync(candidate)) candidates.push({candidate,mtime:fs.statSync(candidate).mtimeMs});
        }
      }
    }
    candidates.sort((a,b)=>b.mtime-a.mtime);
    if (candidates.length) launch.executablePath = candidates[0].candidate;
  }
  const browser = await chromium.launch(launch);
  try {
    const context = await browser.newContext({viewport:{width:1440,height:900},serviceWorkers:"block",acceptDownloads:false});
    const page = await context.newPage();
    await page.route("**/*", async route => {
      const requestUrl = route.request().url();
      if (requestUrl.startsWith("data:") || requestUrl.startsWith("blob:") || requestUrl.startsWith("about:")) return route.continue();
      if (!requestUrl.startsWith("http://") && !requestUrl.startsWith("https://")) return route.abort("blockedbyclient");
      try { if (!(await safeUrl(requestUrl))) return route.abort("blockedbyclient"); }
      catch (_) { return route.abort("blockedbyclient"); }
      return route.continue();
    });
    const consoleErrors = [], pageErrors = [], failedRequests = [];
    page.on("console", msg => { if (msg.type()==="error") consoleErrors.push(msg.text().slice(0,500)); });
    page.on("pageerror", error => pageErrors.push(String(error).slice(0,500)));
    page.on("requestfailed", req => failedRequests.push((req.method()+" "+req.url()+" — "+(req.failure()?.errorText||"failed")).slice(0,500)));
    const response = await page.goto(target,{waitUntil:"domcontentloaded",timeout:30000});
    await page.waitForTimeout(1000);
    const title = await page.title();
    const finalUrl = page.url();
    const intelligence = await page.locator("body").evaluate(el => ({
      text:(el.innerText||"").slice(0,12000),
      headings:[...document.querySelectorAll("h1,h2,h3")].slice(0,60).map(x=>({tag:x.tagName,text:(x.innerText||"").trim().slice(0,180)})),
      controls:[...document.querySelectorAll("a,button,input,select,textarea,[role]")].slice(0,180).map(x=>({
        tag:x.tagName.toLowerCase(),role:x.getAttribute("role")||"",
        label:(x.getAttribute("aria-label")||x.innerText||x.getAttribute("placeholder")||x.getAttribute("name")||"").trim().slice(0,140),
        type:x.getAttribute("type")||"",disabled:!!x.disabled,
        visible:!!(x.offsetWidth||x.offsetHeight||x.getClientRects().length)
      }))
    }));
    const findings=[];
    if(response && response.status()>=400) findings.push({severity:response.status()>=500?"high":"medium",title:"HTTP response error",actual:"Target returned HTTP "+response.status(),expected:"Successful HTTP response"});
    if(!title.trim()) findings.push({severity:"low",title:"Missing document title",actual:"The page title is empty.",expected:"A descriptive document title"});
    if(pageErrors.length) findings.push({severity:"high",title:"Uncaught browser exceptions",actual:pageErrors.length+" page error(s) detected.",evidence:pageErrors.slice(0,10)});
    if(consoleErrors.length) findings.push({severity:"medium",title:"Browser console errors",actual:consoleErrors.length+" console error(s) detected.",evidence:consoleErrors.slice(0,15)});
    if(failedRequests.length) findings.push({severity:"medium",title:"Failed network requests",actual:failedRequests.length+" request(s) failed.",evidence:failedRequests.slice(0,15)});
    if(!intelligence.headings.length) findings.push({severity:"low",title:"No semantic headings detected",actual:"No h1, h2, or h3 elements were found.",expected:"Use a meaningful heading structure"});
    if(!intelligence.controls.length) findings.push({severity:"low",title:"No interactive controls detected",actual:"No links, buttons, form controls, or ARIA-role elements were found."});
    const evidenceDir=input.evidence_dir;
    fs.mkdirSync(evidenceDir,{recursive:true});
    const screenshot=path.join(evidenceDir,"initial-viewport.png");
    let screenshotPath=null;
    try { await page.screenshot({path:screenshot,fullPage:false}); screenshotPath=screenshot; } catch (_) {}
    const report={
      target,final_url:finalUrl,http_status:response?response.status():null,page_title:title,
      captured_at:new Date().toISOString(),viewport:{width:1440,height:900},
      page_intelligence:intelligence,findings,
      browser_errors:{console:consoleErrors.slice(0,30),uncaught:pageErrors.slice(0,20),failed_requests:failedRequests.slice(0,30)},
      coverage:["Initial navigation","Document title","Semantic headings","Interactive element inventory","Console errors","Uncaught page exceptions","Failed network requests"],
      limitations:["This is an initial automated pass, not exhaustive functional or visual coverage.","Authentication flows and destructive actions were not exercised."],
      screenshot:screenshotPath
    };
    process.stdout.write(JSON.stringify(report));
  } finally { await browser.close(); }
}
main().catch(error=>{console.error(error.stack||String(error));process.exit(1);});
