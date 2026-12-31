import json,pathlib,subprocess,sys,tempfile,unittest
import role_workflow as r
HERE=pathlib.Path(__file__).resolve().parent
def command(w,*args,code=0):
    p=subprocess.run([sys.executable,"-B","-S",str(HERE/"role_workflow.py"),"--workspace",str(w),*args],capture_output=True,timeout=25)
    if p.returncode!=code:raise AssertionError((args,p.returncode,p.stderr))
    return json.loads(p.stdout if code==0 else p.stderr)
def role(s,name):return next(x for x in s["roles"] if x["role"]==name)
def approve(w,s,name):return command(w,"approve",name,role(s,name)["approval_hash"],"--event-id","demo-"+name)
class Workflow(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.w=pathlib.Path(t.name).resolve()/"agent-demo-roles-test"
        self.initial=command(self.w,"init")
    def ready(self,name):
        state=command(self.w,"advance")
        if role(state,name)["state"]=="queued":state=command(self.w,"advance")
        self.assertEqual(role(state,name)["state"],"awaiting_approval")
        return state
    def test_three_role_chain_with_explicit_approval_and_exact_proofs(self):
        self.assertFalse(role(self.initial,"planner")["created"])
        for name in r.ROLE_ORDER:
            waiting=self.ready(name)
            first=approve(self.w,waiting,name)
            history=command(self.w,"history")
            self.assertEqual(first,approve(self.w,waiting,name))
            self.assertEqual(history,command(self.w,"history"))
            done=command(self.w,"advance")
            self.assertEqual(role(done,name)["attempts"],[1,1])
            self.assertEqual(role(done,name)["used"],2)
        self.assertTrue(done["workflow_complete"])
        a,b,c=[role(done,n) for n in r.ROLE_ORDER]
        self.assertEqual(b["result"]["input_sha256"],a["proof"]["sha256"])
        self.assertEqual(c["result"]["research_sha256"],a["proof"]["sha256"])
        self.assertEqual(c["result"]["planner_sha256"],b["proof"]["sha256"])
        self.assertEqual(c["result"]["independent_totals"],{"old":260,"new":285,"delta":25})
        self.assertEqual([x["sku"] for x in b["result"]["checks"]],["D","C","A","B"])
        history=command(self.w,"history")
        self.assertEqual(command(self.w,"advance"),done)
        self.assertEqual(history,command(self.w,"history"))
    def test_real_crash_no_handoff_until_recovered(self):
        waiting=self.ready("research");approve(self.w,waiting,"research")
        p=subprocess.run([sys.executable,"-B","-S",str(HERE.parent/"agent.py"),"run",r.PROJECT,"research","--fault","after"],cwd=self.w,capture_output=True,timeout=15)
        self.assertEqual(p.returncode,82)
        current=command(self.w,"status")
        self.assertEqual(role(current,"research")["state"],"running")
        self.assertFalse(role(current,"planner")["created"])
        path=self.w/".agent-core/p-role-demo/research.txt"; ino=path.stat().st_ino
        recovered=command(self.w,"advance")
        self.assertEqual(role(recovered,"research")["state"],"succeeded")
        self.assertFalse(role(recovered,"planner")["created"])
        self.assertEqual(path.stat().st_ino,ino)
        self.assertEqual(role(recovered,"research")["attempts"],[1,1])
        self.assertTrue(role(command(self.w,"advance"),"planner")["created"])
    def test_wrong_hash_and_wrong_role_preserve_gate(self):
        waiting=self.ready("research");hash_=role(waiting,"research")["approval_hash"]
        command(self.w,"approve","planner",hash_,"--event-id","wrong-role",code=2)
        command(self.w,"approve","research","0"*64,"--event-id","wrong-hash",code=2)
        self.assertEqual(command(self.w,"status"),waiting)
        self.assertFalse((self.w/".agent-core/p-role-demo/research.txt").exists())
    def test_corrupt_upstream_not_release_downstream(self):
        waiting=self.ready("research");approve(self.w,waiting,"research");done=command(self.w,"advance")
        path=self.w/".agent-core/p-role-demo/research.txt"; original=path.read_bytes()
        path.write_bytes(b"synthetic corruption")
        state=command(self.w,"advance")
        self.assertEqual(role(state,"research")["state"],"proof_invalid")
        self.assertFalse(role(state,"planner")["created"])
        self.assertEqual(path.read_bytes(),b"synthetic corruption")
        # Explicit synthetic test restoration, never automatic repair.
        path.write_bytes(original)
        self.assertTrue(role(command(self.w,"advance"),"planner")["created"])
    def test_qc_independent_negative(self):
        data=r.research(); research_sha=r.h(r.canonical(data)); plan=r.planner(data,research_sha)
        plan["checks"][0]["delta"]=999
        with self.assertRaisesRegex(ValueError,"QC handoff mismatch"):
            r.quality(data,research_sha,plan,r.h(r.canonical(plan)))
        self.assertFalse(role(command(self.w,"status"),"quality")["created"])
if __name__=="__main__":unittest.main()
