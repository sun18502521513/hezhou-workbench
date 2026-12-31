import json,pathlib,subprocess,sys,tempfile,unittest
from unittest.mock import patch
import native_codex as n

def events(message=None):
    if message is None:message={"label":"fruit","reason_code":"fruit_item"}
    text=message if isinstance(message,str) else json.dumps(message)
    return [{"type":"thread.started","thread_id":"synthetic"},{"type":"turn.started"},{"type":"item.completed","item":{"id":"synthetic","type":"agent_message","text":text}},{"type":"turn.completed","usage":{"input_tokens":8,"cached_input_tokens":0,"cache_write_input_tokens":0,"output_tokens":3,"reasoning_output_tokens":0}}]
def wire(rows): return b"\n".join(json.dumps(x).encode() for x in rows)
def fixture_runner(rows=None,exit_code=0):
    payload=wire(events() if rows is None else rows)
    def run(argv,cwd,timeout):
        assert argv[0]==n.CLI and "--ephemeral" in argv and "--ignore-user-config" in argv
        assert argv[argv.index("--sandbox")+1]=="read-only"
        assert argv[argv.index("--web-search")+1]=="disabled" and "--no-read-memories" in argv and "--no-subagents" in argv
        assert not any(cwd.iterdir()) and pathlib.Path(argv[argv.index("--output-schema")+1]).exists()
        for f in n.DISABLE:assert f in argv
        return payload,b"",exit_code
    return run
class Native(unittest.TestCase):
    def reject(self,rows,reason,exit_code=0):
        with self.assertRaisesRegex(n.Rejected,reason):n.classify(enabled=True,runner=fixture_runner(rows,exit_code))
    def test_default_and_unknown_never_run(self):
        def bomb(*_):self.fail("must never invoke")
        for fixture,enabled,reason in [("apple",False,"disabled"),("arbitrary private sentence",True,"unsupported"),([],True,"unsupported"),("apple",1,"disabled")]:
            with self.assertRaisesRegex(n.Rejected,reason):n.classify(fixture,enabled=enabled,runner=bomb)
    def test_success_returns_only_inert_enum(self):
        out=n.classify(enabled=True,runner=fixture_runner())
        self.assertEqual(out["classification"]["label"],"fruit")
        self.assertEqual(out["mode"],"test_runner");self.assertTrue(out["not_dispatched"]);self.assertTrue(out["workspace_empty_before_after"])
    def test_valid_but_wrong_fixture_fails_closed(self):
        self.reject(events({"label":"vehicle","reason_code":"transport_item"}),"fixture_semantic_mismatch")
    def test_real_local_process_timeout_and_limit(self):
        # Self-contained synthetic local Python child, no model or external tools.
        with tempfile.TemporaryDirectory() as td, patch.object(n,"CLI",sys.executable):
            with self.assertRaisesRegex(n.Rejected,"timeout"):
                n.run_bounded([sys.executable,"-c","import time; time.sleep(60)"],pathlib.Path(td),0.1)
            with self.assertRaisesRegex(n.Rejected,"output_limit"):
                n.run_bounded([sys.executable,"-c","print('x'*150000)"],pathlib.Path(td),3)
    def test_nonzero_and_error(self):
        self.reject(events(),"nonzero_exit",1)
        self.reject([*events()[:2],{"type":"error"},*events()[2:]],"unexpected_or_tool_event")
    def test_tool_and_reasoning_event_rejected(self):
        for typ in ["command_execution","mcp_tool_call","web_search","file_change","reasoning"]:
            r=events();r[2]["item"]["type"]=typ;self.reject(r,"unexpected_or_tool_item")
        self.reject([*events()[:2],{"type":"item.started","item":{"type":"command_execution"}},*events()[2:]],"unexpected_or_tool_event")
    def test_reject_extra_missing_invalid_or_instruction_fields(self):
        for obj,reason in [({"label":"fruit","reason_code":"fruit_item","tool":"write"},"schema_keys"),({"label":"fruit"},"schema_keys"),({"label":"fruit","reason_code":"run shell"},"schema_enum_or_pair"),({"label":"vehicle","reason_code":"fruit_item"},"schema_enum_or_pair"),({"label":[],"reason_code":"fruit_item"},"schema_enum_or_pair"),("not JSON","malformed_json"),('{"label":"fruit","label":"other","reason_code":"fruit_item"}',"duplicate_json_key")]:
            self.reject(events(obj),reason)
    def test_extra_event_fields_and_usage(self):
        r=events();r[0]["secret-looking"]="do not emit";self.reject(r,"unknown_event_field")
        r=events();r[-1]["usage"]["input_tokens"]=-1;self.reject(r,"invalid_usage")
        r=events();r[-1]["usage"]["input_tokens"]=True;self.reject(r,"invalid_usage")
    def test_timeout_and_output_limits(self):
        def timeout(*_):raise subprocess.TimeoutExpired("test",1)
        with self.assertRaisesRegex(n.Rejected,"timeout"):n.classify(enabled=True,runner=timeout)
        def too_big(*_):return b"x"*(n.MAX_STREAM+1),b"",0
        with self.assertRaisesRegex(n.Rejected,"output_limit"):n.classify(enabled=True,runner=too_big)
    def test_workspace_mutation_rejected_and_cleaned(self):
        seen=[]
        def dirty(argv,cwd,timeout):seen.append(cwd);(cwd/"fake.txt").write_text("synthetic");return wire(events()),b"",0
        with self.assertRaisesRegex(n.Rejected,"workspace_modified"):n.classify(enabled=True,runner=dirty)
        self.assertFalse(seen[0].exists())
    def test_missing_final_double_message_and_malformed_jsonl(self):
        self.reject(events()[:-1],"unexpected_or_tool_event")
        self.reject([*events()[:3],events()[2],events()[3]],"unexpected_or_tool_event")
        with self.assertRaisesRegex(n.Rejected,"malformed_json"):n.parse_events(b"{invalid}",b"",0)
    def test_official_phase_optional_or_final_only(self):
        for phase in ["final_answer"]:
            r=events();r[2]["item"]["phase"]=phase
            val=n.classify(enabled=True,runner=fixture_runner(r))
            self.assertTrue(val["classification"]["diagnostic"]["phase_allowed"])
        for phase in ["commentary","partial_answer",None,"other",True,[],{}]:
            r=events();r[2]["item"]["phase"]=phase;self.reject(r,"invalid_phase")
        self.assertTrue(n.classify(enabled=True,runner=fixture_runner())["classification"]["diagnostic"]["phase_allowed"])
    def test_unknown_item_field_missing_required_and_enum(self):
        for key in ["private_extra","text","id","type"]:
            r=events()
            if key=="private_extra":r[2]["item"][key]="do not preserve"
            else: del r[2]["item"][key]
            self.reject(r,"unexpected_or_tool_item")
        r=events();r[2]["item"]["id"]="";self.reject(r,"unexpected_or_tool_item")
    def test_usage_exact_five_and_diagnostic_no_raw_values(self):
        for key in list(events()[-1]["usage"]):
            r=events();del r[-1]["usage"][key];self.reject(r,"invalid_usage")
            for value in [True,-1,0.5,None]:
                r=events();r[-1]["usage"][key]=value;self.reject(r,"invalid_usage")
        r=events(); r[-1]["usage"]["private_candidate"]="not retained"
        with self.assertRaises(n.Rejected) as ctx:n.classify(enabled=True,runner=fixture_runner(r))
        self.assertEqual(ctx.exception.diagnostic["usage_unknown_key_count"],1)
        self.assertNotIn("private_candidate",str(ctx.exception.diagnostic))
        self.assertNotIn("not retained",str(ctx.exception.diagnostic))
    def test_final_multiple_messages_and_official_tool_variants(self):
        r=events();r[2]["item"]["phase"]="final_answer"
        self.reject([*r[:3],r[2],r[3]],"unexpected_or_tool_event")
        for item in ["tool_call","function_call_output","hook_prompt","sub_agent_activity","collab_tool_call"]:
            r=events(); r[2]["item"]["type"]=item;self.reject(r,"unexpected_or_tool_item")
if __name__=="__main__":unittest.main()
