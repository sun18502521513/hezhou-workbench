"""Offline functional tests via real isolated CLI processes."""
import json, pathlib, subprocess, sys, tempfile, sqlite3, unittest
HERE=pathlib.Path(__file__).resolve().parent
def invoke(w,*args,code=0):
    p=subprocess.run([sys.executable,"-B","-S",str(HERE/"daily_queue.py"),"--workspace",str(w),*args],
                     capture_output=True,timeout=20)
    if p.returncode!=code: raise AssertionError((args,p.returncode,p.stderr))
    return json.loads(p.stdout if code==0 else p.stderr)
def job(s,key): return next(x for x in s["jobs"] if x["goal"]==key)
class Queue(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.workspace=pathlib.Path(tmp.name).resolve()/"agent-demo-test"
        self.initial=invoke(self.workspace,"init")
        self.assertEqual(self.initial["counts"],{"queued":3})
    def awaiting(self):
        s=invoke(self.workspace,"work")["status"]
        self.assertEqual(s["counts"],{"awaiting_approval":3})
        self.assertTrue(all(j["used"]==0 for j in s["jobs"]))
        return s
    def approve(self,s,key,ev):
        return invoke(self.workspace,"approve",key,job(s,key)["approval_hash"],"--event-id",ev)
    def test_daily_complete_pause_resume_explicit_approval(self):
        w=self.workspace; s=self.awaiting()
        invoke(w,"pause")
        for i,key in enumerate(("daily-total","category-view","refund-check")): self.approve(s,key,f"user{i}")
        # All separate CLI processes have exited; pause policy persists.
        paused=invoke(w,"work")
        self.assertEqual(paused["rounds"][0]["outcome"],"paused")
        self.assertFalse((w/".agent-core/p-personal-demo").joinpath("daily-total.txt").exists())
        invoke(w,"resume")
        done=invoke(w,"work")["status"]
        self.assertEqual(done["counts"],{"succeeded":3})
        self.assertEqual(sum(j["used"] for j in done["jobs"]),6)
        self.assertTrue(all("verified" in j and j["attempts"]==[1,1] for j in done["jobs"]))
        self.assertIn("76.40",(w/job(done,"daily-total")["artifact_path"]).read_text())
        self.assertIn("food: CNY 42.50",(w/job(done,"category-view")["artifact_path"]).read_text())
        self.assertEqual(invoke(w,"work")["status"],done)
    def test_wrong_hash_cross_goal_replay_denial_cancel(self):
        w=self.workspace; s=self.awaiting()
        h=job(s,"daily-total")["approval_hash"]
        invoke(w,"approve","category-view",h,"--event-id","wrong",code=2)
        self.approve(s,"daily-total","once")
        self.approve(s,"daily-total","once")
        invoke(w,"deny","daily-total",h,"--event-id","once",code=2)
        invoke(w,"deny","category-view",job(s,"category-view")["approval_hash"],"--event-id","deny")
        invoke(w,"cancel","refund-check")
        result=invoke(w,"work")["status"]
        self.assertEqual(result["counts"],{"succeeded":1,"blocked":1,"cancelled":1})
        self.assertEqual(sum(j["used"] for j in result["jobs"]),2)
    def test_core_crash_after_publish_resume(self):
        w=self.workspace; s=self.awaiting(); self.approve(s,"daily-total","once")
        p=subprocess.run([sys.executable,"-B","-S",str(HERE/"agent.py"),"run","personal-demo",
                          "daily-total","--fault","after"],cwd=w,capture_output=True,timeout=10)
        self.assertEqual(p.returncode,82)
        g=job(invoke(w,"status"),"daily-total")
        self.assertEqual((g["state"],g["used"]),("running",1))
        path=w/g["artifact_path"]; before=path.stat().st_ino
        r=job(invoke(w,"work")["status"],"daily-total")
        self.assertEqual((r["state"],r["used"],r["attempts"]),("succeeded",2,[1,1]))
        self.assertEqual(path.stat().st_ino,before)
    def test_live_verification_failure_no_rewrite(self):
        w=self.workspace; s=self.awaiting(); self.approve(s,"daily-total","once")
        r=job(invoke(w,"work")["status"],"daily-total")
        path=w/r["artifact_path"]; path.write_text("synthetic altered")
        r=job(invoke(w,"work")["status"],"daily-total")
        self.assertEqual(r["state"],"verification_failed")
        self.assertNotIn("verified",r); self.assertEqual(path.read_text(),"synthetic altered")
        self.assertEqual(r["used"],2)
    def test_existing_workspace_refused_and_changed_goal_contract(self):
        w=self.workspace
        self.assertIn("error",invoke(w,"init",code=2))
        with sqlite3.connect(w/".agent-core/state.db") as db:
            db.execute("UPDATE goals SET expected='synthetic changed content' WHERE goal='daily-total'")
        self.assertIn("contract changed",invoke(w,"work",code=2)["error"])
        self.assertFalse((w/".agent-core/p-personal-demo/daily-total.txt").exists())
    def test_actual_destination_conflict_visible(self):
        w=self.workspace; s=self.awaiting(); self.approve(s,"daily-total","once")
        path=w/".agent-core/p-personal-demo/daily-total.txt"; path.write_text("synthetic unrelated")
        r=job(invoke(w,"work")["status"],"daily-total")
        self.assertEqual((r["state"],r["used"]),("blocked",0))
        self.assertIn("exists",r["reason"])
        self.assertEqual(path.read_text(),"synthetic unrelated")
if __name__=="__main__": unittest.main()
