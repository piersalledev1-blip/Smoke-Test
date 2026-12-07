import json
import os
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PROXY = ROOT / "backend" / "smoke_test" / "safe_proxy.cjs"
NODE = shutil.which("node")


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"local-test-ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


@unittest.skipUnless(NODE, "Node is required for proxy integration tests")
class SafeProxyTests(unittest.TestCase):
    def setUp(self):
        self.servers = []
        self.threads = []
        for _ in range(2):
            server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.servers.append(server)
            self.threads.append(thread)

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def _run_proxy_checks(self, allowed_origin):
        env = os.environ.copy()
        env.pop("SMOKE_TEST_ALLOW_LOCALHOST", None)
        if allowed_origin:
            env["SMOKE_TEST_LOCAL_ORIGIN"] = allowed_origin
        else:
            env.pop("SMOKE_TEST_LOCAL_ORIGIN", None)
        script = r"""
const http=require("node:http");
const {createPinnedProxy,publicAddress}=require(process.argv[1]);
(async()=>{
 const proxy=await createPinnedProxy();
 const port=Number(new URL(proxy.server).port);
 const request=url=>new Promise((resolve,reject)=>{
  const req=http.request({host:"127.0.0.1",port,path:url,headers:{Host:new URL(url).host}},res=>{
   let body="";res.setEncoding("utf8");res.on("data",x=>body+=x);res.on("end",()=>resolve({status:res.statusCode,body}));
  });req.on("error",reject);req.end();
 });
 try {
  const first=await request(process.argv[2]);
  const second=await request(process.argv[3]);
  const blockedNoOrigin=publicAddress("127.0.0.1")===false;
  const blockedPrivateV6=publicAddress("fd00::1")===false;
  const blockedMapped=publicAddress("::ffff:127.0.0.1")===false;
  process.stdout.write(JSON.stringify({first,second,blockedNoOrigin,blockedPrivateV6,blockedMapped}));
 } finally {await proxy.close()}
})().catch(e=>{process.stderr.write(String(e.stack||e));process.exit(1)});
"""
        return subprocess.run(
            [NODE, "-e", script, str(PROXY),
             f"http://127.0.0.1:{self.servers[0].server_port}/",
             f"http://127.0.0.1:{self.servers[1].server_port}/"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=True
        )

    def test_loopback_is_only_reachable_at_the_exact_authorized_origin(self):
        origin = f"http://127.0.0.1:{self.servers[0].server_port}"
        result = json.loads(self._run_proxy_checks(origin).stdout)
        self.assertEqual(result["first"], {"status": 200, "body": "local-test-ok"})
        self.assertEqual(result["second"]["status"], 502)
        self.assertTrue(result["blockedNoOrigin"])
        self.assertTrue(result["blockedPrivateV6"])
        self.assertTrue(result["blockedMapped"])

    def test_loopback_is_blocked_without_an_explicit_local_origin(self):
        result = json.loads(self._run_proxy_checks(None).stdout)
        self.assertEqual(result["first"]["status"], 502)
        self.assertEqual(result["second"]["status"], 502)

    def test_browser_workers_do_not_bypass_loopback_proxying(self):
        for name in ("agent_probe.cjs", "browser_worker.cjs"):
            source = (ROOT / "backend" / "smoke_test" / name).read_text()
            self.assertNotIn('bypass:"<-loopback>"', source)
            self.assertIn("launch.proxy={server:proxyHandle.server};", source)

    def test_browser_workers_block_native_and_programmatic_form_submissions(self):
        probe = (ROOT / "backend" / "smoke_test" / "agent_probe.cjs").read_text()
        worker = (ROOT / "backend" / "smoke_test" / "browser_worker.cjs").read_text()
        for source in (probe, worker):
            self.assertIn('event.preventDefault()', source)
            self.assertIn('event.stopImmediatePropagation()', source)
            self.assertIn('HTMLFormElement.prototype[method]=function()', source)
        self.assertIn('if(meta.inForm&&(meta.submit||meta.tag==="button"&&meta.type!=="button"))', probe)
        self.assertNotIn('blockFormNavigation', worker)


if __name__ == "__main__":
    unittest.main()
