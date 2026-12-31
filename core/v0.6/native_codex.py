"""Explicitly opt-in synthetic-only, read-only native subscription classification.
Never an Action Provider. No output flows into the writer, planner or executor."""
import argparse, json, os, pathlib, selectors, signal, subprocess, sys, tempfile, time
CLI = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
FIXTURES = {
    "apple": ("篮子里放了一颗青苹果。", "fruit", "fruit_item"),
    "bus": ("门口停着一辆黄色公共汽车。", "vehicle", "transport_item"),
    "cup": ("桌面放着一个空杯子。", "other", "other_item"),
}
LABELS = {"fruit":"fruit_item","vehicle":"transport_item","other":"other_item"}
SCHEMA = {"type":"object","properties":{"label":{"type":"string","enum":list(LABELS)},"reason_code":{"type":"string","enum":list(LABELS.values())}},"required":["label","reason_code"],"additionalProperties":False}
DISABLE = ("shell_tool","unified_exec","browser_use","browser_use_external","browser_use_full_cdp_access","plugins","remote_plugin","skill_mcp_dependency_install","tool_suggest")
MAX_STREAM = 131072
TIMEOUT = 45
class Rejected(RuntimeError):
    def __init__(self, reason, diagnostic=None):
        super().__init__(reason)
        self.diagnostic = diagnostic or {}

def strict_json(text):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            if k in out: raise Rejected("duplicate_json_key")
            out[k] = v
        return out
    def invalid(_): raise Rejected("nonfinite_json")
    try: return json.loads(text,object_pairs_hook=unique,parse_constant=invalid)
    except (ValueError,TypeError,RecursionError,UnicodeError) as e: raise Rejected("malformed_json") from e

def parse_events(stdout, stderr, exit_code):
    if type(exit_code) is not int or exit_code != 0: raise Rejected("nonzero_exit")
    if not isinstance(stdout, bytes) or not isinstance(stderr, bytes): raise Rejected("invalid_transport")
    if len(stdout)>MAX_STREAM or len(stderr)>MAX_STREAM: raise Rejected("output_limit")
    try: raw=stdout.decode("utf-8","strict")
    except UnicodeError as e: raise Rejected("bad_utf8") from e
    rows=[strict_json(line) for line in raw.splitlines() if line.strip()]
    if not all(isinstance(x,dict) for x in rows): raise Rejected("malformed_event")
    actual=[x.get("type") for x in rows]
    if actual != ["thread.started","turn.started","item.completed","turn.completed"]:
        raise Rejected("unexpected_or_tool_event")
    allowed=[{"type","thread_id"},{"type"},{"type","item"},{"type","usage"}]
    if any(set(e)!=a for e,a in zip(rows,allowed)): raise Rejected("unknown_event_field")
    item=rows[2].get("item")
    required={"id","type","text"}
    allowed_item=required|{"phase"}
    diagnostic={"item_is_object":isinstance(item,dict)}
    if isinstance(item,dict):
        diagnostic.update(item_is_agent_message=item.get("type")=="agent_message",
                          missing_key_count=len(required-set(item)),
                          unknown_key_count=len(set(item)-allowed_item),
                          phase_present="phase" in item,
                          phase_allowed="phase" not in item or item["phase"]=="final_answer")
    if not isinstance(item,dict) or required-set(item) or set(item)-allowed_item or item.get("type")!="agent_message" or not isinstance(item.get("id"),str) or not item["id"]:
        raise Rejected("unexpected_or_tool_item",diagnostic)
    if not diagnostic["phase_allowed"]: raise Rejected("invalid_phase",diagnostic)
    text=item["text"]
    if not isinstance(text,str): raise Rejected("response_size")
    try: size=len(text.encode("utf-8","strict"))
    except UnicodeError as e: raise Rejected("bad_utf8") from e
    if not 1<=size<=512: raise Rejected("response_size")
    message=strict_json(text)
    if not isinstance(message,dict) or set(message)!={"label","reason_code"}: raise Rejected("schema_keys")
    label,reason=message["label"],message["reason_code"]
    if not isinstance(label,str) or not isinstance(reason,str) or LABELS.get(label)!=reason: raise Rejected("schema_enum_or_pair")
    raw_usage=rows[-1].get("usage")
    allowed_usage={"input_tokens","cached_input_tokens","cache_write_input_tokens","output_tokens","reasoning_output_tokens"}
    diagnostic["usage_keys_exact"]=isinstance(raw_usage,dict) and set(raw_usage)==allowed_usage
    if isinstance(raw_usage,dict):
        diagnostic["usage_unknown_key_count"]=len(set(raw_usage)-allowed_usage)
        diagnostic["usage_missing_key_count"]=len(allowed_usage-set(raw_usage))
    diagnostic["usage_all_nonnegative_int"]=isinstance(raw_usage,dict) and all(type(v) is int and v>=0 for v in raw_usage.values())
    if not diagnostic["usage_keys_exact"] or not diagnostic["usage_all_nonnegative_int"]:
        raise Rejected("invalid_usage",diagnostic)
    return {"label":label,"reason_code":reason,"diagnostic":diagnostic,"observed_tool_events":0}

def args_for(fixture, workspace, schema):
    # No free-form prompt, executable, extra argv, environment configuration or source data.
    if not isinstance(fixture,str) or fixture not in FIXTURES: raise Rejected("unsupported_fixture")
    sentence=FIXTURES[fixture][0]
    prompt="只分类固定虚构合成句。禁止任何工具调用、文件读取写入、网络搜索和子任务。严格输出schema JSON。label对应fruit、vehicle、other；reason_code分别为fruit_item、transport_item、other_item。句子："+sentence
    if len(prompt.encode("utf-8"))>1024: raise Rejected("input_limit")
    args=[CLI,"-a","never","exec","--sandbox","read-only","--web-search","disabled","--no-read-memories","--no-subagents","--ephemeral","--ignore-user-config"]
    for feature in DISABLE: args.extend(["--disable",feature])
    args.extend(["--cd",str(workspace),"--skip-git-repo-check","--output-schema",str(schema),"--json","--color","never",prompt])
    return args

def run_bounded(argv, cwd, timeout=TIMEOUT):
    # The sole child command is the fixed native CLI. Inherit existing native login;
    # never open credential files, read secret environment variables, or alter config.
    if not argv or argv[0]!=CLI: raise Rejected("wrong_executable")
    try:
        p=subprocess.Popen(argv,cwd=str(cwd),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    except OSError as e: raise Rejected("spawn_failed") from e
    deadline=time.monotonic()+timeout; buffers={"out":bytearray(),"err":bytearray()}; completed=False
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stdout,selectors.EVENT_READ,"out")
            sel.register(p.stderr,selectors.EVENT_READ,"err")
            while sel.get_map():
                remaining=deadline-time.monotonic()
                if remaining<=0: raise Rejected("timeout")
                for key,_ in sel.select(remaining):
                    chunk=os.read(key.fileobj.fileno(),8192)
                    if not chunk: sel.unregister(key.fileobj); continue
                    buf=buffers[key.data];buf.extend(chunk)
                    if len(buf)>MAX_STREAM: raise Rejected("output_limit")
            remaining=deadline-time.monotonic()
            if remaining<=0: raise Rejected("timeout")
            try: code=p.wait(timeout=remaining)
            except subprocess.TimeoutExpired as e: raise Rejected("timeout") from e
        completed=True
        return bytes(buffers["out"]), bytes(buffers["err"]),code
    finally:
        if not completed or p.poll() is None:
            try: os.killpg(p.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            p.wait()
        p.stdout.close();p.stderr.close()

def classify(fixture="apple", *, enabled=False, runner=None):
    if enabled is not True: raise Rejected("provider_disabled")
    if not isinstance(fixture,str) or fixture not in FIXTURES: raise Rejected("unsupported_fixture")
    # Injected runner is test-only. No CLI option to choose a runner or executable.
    use_runner = runner or run_bounded
    if runner is None and (not pathlib.Path(CLI).is_file() or not os.access(CLI,os.X_OK)): raise Rejected("missing_native_cli")
    now=time.monotonic()
    with tempfile.TemporaryDirectory(prefix="nucleus-native-probe-") as td:
        root=pathlib.Path(td).resolve(); empty=root/"empty"; empty.mkdir(mode=0o700)
        schema=root/"schema.json"
        schema.write_text(json.dumps(SCHEMA,ensure_ascii=False),encoding="utf-8")
        if any(empty.iterdir()): raise Rejected("workspace_not_empty")
        argv=args_for(fixture,empty,schema)
        try: stdout,stderr,exit_code=use_runner(argv,empty,TIMEOUT)
        except subprocess.TimeoutExpired as e: raise Rejected("timeout") from e
        if any(empty.iterdir()): raise Rejected("workspace_modified")
        if time.monotonic()-now > TIMEOUT+2: raise Rejected("timeout")
        value=parse_events(stdout,stderr,exit_code)
        if (value["label"],value["reason_code"])!=FIXTURES[fixture][1:]: raise Rejected("fixture_semantic_mismatch")
        # Return an inert classification, not Action objects, commands, free text
        # or instruction-bearing arguments. Caller cannot supply file paths.
        return {"mode":"native_cli_synthetic" if runner is None else "test_runner",
                "fixture":fixture,"classification":value,"elapsed_ms":round((time.monotonic()-now)*1000),
                "workspace_empty_before_after":True,"not_dispatched":True}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixture",choices=tuple(FIXTURES),default="apple")
    p.add_argument("--enable-native",action="store_true",help="explicit synthetic-only one-shot opt-in")
    a=p.parse_args()
    try: print(json.dumps(classify(a.fixture,enabled=a.enable_native),ensure_ascii=False));return 0
    except Rejected as e:
        print(json.dumps({"status":"rejected","reason":str(e),"diagnostic":e.diagnostic},ensure_ascii=False),file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
