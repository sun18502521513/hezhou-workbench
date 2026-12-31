"""Synthetic real queue, local HTTP and isolated browser checks; no external sites."""
import json, pathlib, subprocess, sys, tempfile, urllib.request, urllib.error, unittest
from http.client import HTTPConnection
HERE=pathlib.Path(__file__).resolve().parent
CHROME=pathlib.Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
def command(w,*args):
    p=subprocess.run([sys.executable,"-B","-S",str(HERE/"daily_queue.py"),"--workspace",str(w),*args],capture_output=True,timeout=20)
    if p.returncode: raise AssertionError(p.stderr)
    return json.loads(p.stdout)
def get(url):
    with urllib.request.urlopen(url,timeout=15) as f: return f.status,f.read(),dict(f.headers)
class Monitor(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory(); self.addCleanup(td.cleanup); self.tmp=pathlib.Path(td.name).resolve()
        self.w=self.tmp/"agent-demo-ui"
        command(self.w,"init")
        self.p=subprocess.Popen([sys.executable,"-B","-S",str(HERE/"monitor.py"),"--workspace",str(self.w),"--port","0"],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        self.addCleanup(self.stop)
        self.url=self.p.stdout.readline().strip()
        self.assertTrue(self.url.startswith("http://127.0.0.1:"))
    def stop(self):
        if self.p.poll() is None: self.p.terminate()
        self.p.communicate(timeout=5)
    def api(self):
        code,body,headers=get(self.url+"api/status")
        self.assertEqual(code,200)
        self.assertEqual(headers["Cache-Control"],"no-store")
        return json.loads(body)["status"]
    def test_live_paused_approval_and_completion(self):
        pending=command(self.w,"work")["status"]
        command(self.w,"pause")
        s=self.api()
        self.assertTrue(s["paused"])
        self.assertEqual(s["counts"],{"awaiting_approval":3})
        self.assertEqual(s["jobs"][0]["approval_hash"],pending["jobs"][0]["approval_hash"])
        for i,job in enumerate(s["jobs"]): command(self.w,"approve",job["goal"],job["approval_hash"],"--event-id",f"synthetic-{i}")
        self.assertEqual(command(self.w,"work")["rounds"][0]["outcome"],"paused")
        command(self.w,"resume"); command(self.w,"work")
        done=self.api(); self.assertEqual(done["counts"],{"succeeded":3})
        self.assertTrue(all(j["verified"]["sha256"] and j["used"]==2 for j in done["jobs"]))
        self.assertEqual(self.api(),done)
    def test_http_write_cross_origin_and_unknown_path_rejected(self):
        before=self.api()
        port=int(self.url.split(":")[-1].rstrip("/"))
        conn=HTTPConnection("127.0.0.1",port,timeout=5); self.addCleanup(conn.close)
        conn.request("POST","/api/status",body="pause"); res=conn.getresponse(); self.assertEqual(res.status,405);res.read()
        conn.request("GET","/api/status",headers={"Host":"not-local.invalid"});res=conn.getresponse();self.assertEqual(res.status,400);res.read()
        conn.request("GET","/../../../../etc/passwd");res=conn.getresponse();self.assertEqual(res.status,404);res.read()
        self.assertEqual(before,self.api())
    def test_real_blocked_target_and_failed_read(self):
        s=command(self.w,"work")["status"]; j=s["jobs"][0]
        command(self.w,"approve",j["goal"],j["approval_hash"],"--event-id","synthetic")
        (self.w/j["artifact_path"]).write_text("external synthetic")
        command(self.w,"work")
        blocked=self.api()["jobs"][0];self.assertEqual(blocked["state"],"blocked");self.assertIn("exists",blocked["reason"])
        import sqlite3
        with sqlite3.connect(self.w/".agent-core/state.db") as db: db.execute("UPDATE goals SET expected='synthetic contract drift' WHERE goal='daily-total'")
        with self.assertRaises(urllib.error.HTTPError) as err: get(self.url+"api/status")
        self.assertEqual(err.exception.code,503)
        self.assertIn("不显示旧数据",err.exception.read().decode())
    def test_browser_two_real_states(self):
        if not CHROME.exists(): self.skipTest("installed browser absent")
        def browser(name):
            profile=str(self.tmp/("chrome-"+name))
            flags=[str(CHROME),"--headless=new","--disable-gpu","--disable-background-networking","--disable-component-update",
                   "--disable-sync","--no-first-run","--no-default-browser-check","--no-proxy-server",
                   "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1",
                   "--user-data-dir="+profile,"--window-size=1440,1050","--virtual-time-budget=8000"]
            p=subprocess.run(flags+["--dump-dom",self.url],capture_output=True,timeout=35)
            self.assertEqual(p.returncode,0)
            return p.stdout.decode("utf-8","replace")
        waiting=command(self.w,"work")["status"]; command(self.w,"pause")
        first=browser("waiting")
        self.assertIn("已暂停",first); self.assertIn("等待审批",first)
        self.assertIn(waiting["jobs"][0]["approval_hash"],first)
        self.assertIn("已独立验真",first)
        for i,j in enumerate(waiting["jobs"]): command(self.w,"approve",j["goal"],j["approval_hash"],"--event-id",f"test-{i}")
        command(self.w,"resume"); command(self.w,"work")
        second=browser("done")
        self.assertIn("已验真",second);self.assertIn("6 / 6",second)
        proof=self.api()["jobs"][0]["verified"]["sha256"];self.assertIn(proof,second)
if __name__=="__main__": unittest.main()
