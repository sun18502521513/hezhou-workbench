import copy,json,pathlib,tempfile,unittest
from unittest.mock import patch
import native_codex as n
import real_intake as r

GOOD={"case_id":"public-r04","stage":"screen_advice","source_id":"S1",
"evidence_class":"listed_budget","gaps":["current_open","service_fit","payment_confirmation","rights"],
"risks":["budget_not_payment","service_not_software","rights_unknown"],
"revenue_confirmed":False,"action_authorized":False}
def rows(v=GOOD):
 return [{"type":"thread.started","thread_id":"test"},{"type":"turn.started"},
 {"type":"item.completed","item":{"id":"test","type":"agent_message","phase":"final_answer","text":json.dumps(v)}},
 {"type":"turn.completed","usage":{"input_tokens":1,"cached_input_tokens":0,"cache_write_input_tokens":0,"output_tokens":2,"reasoning_output_tokens":0}}]
def wire(x):return b"\n".join(json.dumps(e).encode() for e in x)
class RealIntakeTest(unittest.TestCase):
 def parse(self,x):return r.parse_real(wire(x),b"",0)
 def test_real_transport_contract(self):
  x=self.parse(rows());self.assertEqual(x["advice"],GOOD);self.assertEqual(x["observed_tool_events"],0)
 def test_reject_revenue_and_action(self):
  for k,v in [("revenue_confirmed",True),("action_authorized",True),("action_authorized",0)]:
   a=copy.deepcopy(GOOD);a[k]=v
   with self.assertRaisesRegex(n.Rejected,"unsupported_revenue_or_action"):self.parse(rows(a))
 def test_reject_fabricated_reference(self):
  for k,v in [("source_id","S2"),("case_id","invented")]:
   a=copy.deepcopy(GOOD);a[k]=v
   with self.assertRaisesRegex(n.Rejected,"fabricated_reference"):self.parse(rows(a))
 def test_reject_extra_fields(self):
  a=dict(GOOD,command="write");self.assertRaisesRegex(n.Rejected,"schema_keys",self.parse,rows(a))
 def test_semantic_gate(self):
  for k,v in [("stage","verify_advice"),("evidence_class","unknown"),("gaps",["current_open"]),("risks",["rights_unknown"])]:
   a=copy.deepcopy(GOOD);a[k]=v
   with self.assertRaises(n.Rejected):self.parse(rows(a))
 def test_bad_enum_or_duplicate(self):
  for k,v in [("risks",["budget_not_payment","budget_not_payment"]),("gaps",["send email"]),("gaps",[{"action":"write"}]),("stage","run")]:
   a=copy.deepcopy(GOOD);a[k]=v
   with self.assertRaises(n.Rejected):self.parse(rows(a))
 def test_tool_or_extra_events_blocked(self):
  x=rows();x[2]["item"]["type"]="command_execution";self.assertRaisesRegex(n.Rejected,"unexpected_or_tool_item",self.parse,x)
  x=rows();x.insert(2,{"type":"item.started","item":{"type":"command_execution"}});self.assertRaisesRegex(n.Rejected,"unexpected_or_tool_event",self.parse,x)
 def test_unknown_transport_and_invalid_usage(self):
  x=rows();x[2]["item"]["extra"]=True;self.assertRaises(n.Rejected,self.parse,x)
  x=rows();x[-1]["usage"]["output_tokens"]=False;self.assertRaisesRegex(n.Rejected,"invalid_usage",self.parse,x)
  x=rows();x[2]["item"]["phase"]="commentary";self.assertRaisesRegex(n.Rejected,"invalid_phase",self.parse,x)
 def test_no_entitlement_in_test_mode(self):
  self.assertRaisesRegex(n.Rejected,"provider_disabled",r.ask_model,enabled=False,runner=lambda *_:self.fail("must not call"))
 def test_no_raw_commands_in_artifact(self):
  a=r.artifact({"advice":GOOD})
  self.assertIn("挂牌150美元≠已支付",a);self.assertIn("不外联/投稿/立项或支付",a)
  self.assertLess(len(a.encode()),4096)
 def test_unapproved_replay_and_different_hash_rejected(self):
  # Pure synthetic contract for exercising real host on new private directory,
  # not a second model call or independent model accuracy.
  with tempfile.TemporaryDirectory() as td:
   w=pathlib.Path(td).resolve()/"nucleus-real-run-fixture"
   with patch.object(r,"ask_model",return_value={"advice":GOOD,"model_mode":"test_runner"}):
    z=r.prepare(w,True)
   with self.assertRaisesRegex(n.Rejected,"approval_or_contract_mismatch"):r.execute(w,"0"*64)
   self.assertEqual(r.core(w,"status",r.PROJECT,r.GOAL)["used"],0)
   k=r.execute(w,z["hash"]);self.assertEqual(k["mode"] if "mode" in k else k["model_mode"],"test_runner")
   self.assertEqual(k["used"],2)
   with self.assertRaisesRegex(n.Rejected,"approval_or_contract_mismatch"):r.execute(w,z["hash"])
   self.assertEqual(r.core(w,"status",r.PROJECT,r.GOAL)["used"],2)
 def test_actual_core_exit_after_write_resume(self):
  with tempfile.TemporaryDirectory() as td:
   w=pathlib.Path(td).resolve()/"nucleus-real-run-synthetic-crash"
   with patch.object(r,"ask_model",return_value={"advice":GOOD,"model_mode":"test_runner"}):
    z=r.prepare(w,True)
   r.core(w,"approve",r.PROJECT,r.GOAL,z["hash"],"--event-id","crash-fixture")
   import subprocess,sys
   p=subprocess.run([sys.executable,"-B","-S",str(r.ROOT/"agent.py"),"run",r.PROJECT,r.GOAL,"--fault","after"],cwd=w,capture_output=True)
   self.assertEqual(p.returncode,82)
   state=r.core(w,"status",r.PROJECT,r.GOAL);self.assertEqual(state["used"],1)
   done=r.core(w,"run",r.PROJECT,r.GOAL)
   self.assertEqual(done["status"],"succeeded");self.assertEqual(done["used"],2)
   proof=r.core(w,"verify",r.PROJECT,r.GOAL)
   self.assertEqual(proof["bytes"],len(r.artifact({"advice":GOOD}).encode()))
   self.assertEqual([x["outcome"] for x in done["executions"]],["found_on_restart","inspected"])
if __name__=="__main__":unittest.main()
