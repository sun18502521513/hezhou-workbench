"""Three deterministic specialist roles, one bounded offline core; no model or external calls."""
import argparse, contextlib, fcntl, hashlib, json, os, pathlib, stat, subprocess, sys
HERE=pathlib.Path(__file__).resolve().parent
CORE_ROOT=HERE.parent
sys.path.insert(0,str(CORE_ROOT))
from local_tools import Action, DIR, read_file, regular
PROJECT="role-demo"
ROLE_ORDER=("research","planner","quality")
LABELS={"research":"报价研究员","planner":"复核规划员","quality":"质检复核员"}
OLD={"A":(10,10),"B":(5,20),"D":(2,30)}
NEW={"A":(10,12),"B":(6,20),"C":(3,15)}
MARK=b"synthetic-role-handoff-v1\n"
def canonical(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n"
def h(text): return hashlib.sha256(text.encode()).hexdigest()
def research():
    rows=[]
    for k in sorted(set(OLD)|set(NEW)):
        q0,p0=OLD.get(k,(0,0));q1,p1=NEW.get(k,(0,0))
        rows.append({"sku":k,"old":q0*p0,"new":q1*p1,"delta":q1*p1-q0*p0,
                     "kind":"added" if k not in OLD else "removed" if k not in NEW else "changed"})
    return {"role":"research","fixture":"synthetic","currency":"CNY","rows":rows,
            "old_total":sum(r["old"] for r in rows),"new_total":sum(r["new"] for r in rows),
            "delta":sum(r["delta"] for r in rows)}
def planner(data,proof):
    if data!=research(): raise ValueError("research semantics invalid")
    order=sorted(data["rows"],key=lambda r:(-abs(r["delta"]),r["sku"]))
    return {"role":"planner","input_sha256":proof,"delta":data["delta"],
            "checks":[{"sku":r["sku"],"delta":r["delta"],"task":"confirm removal" if r["kind"]=="removed" else
                       "confirm addition" if r["kind"]=="added" else "confirm quantity/price"} for r in order],
            "external_action":"none"}
def quality(research_data,research_sha,plan_data,plan_sha):
    # Independent aggregation directly from the input fixture, not research totals.
    old=sum(q*p for q,p in OLD.values());new=sum(q*p for q,p in NEW.values())
    expected={k:NEW.get(k,(0,0))[0]*NEW.get(k,(0,0))[1]-OLD.get(k,(0,0))[0]*OLD.get(k,(0,0))[1] for k in OLD.keys()|NEW.keys()}
    actual={r["sku"]:r["delta"] for r in research_data["rows"]}
    ordered=sorted(expected,key=lambda k:(-abs(expected[k]),k))
    if (research_data["old_total"],research_data["new_total"],research_data["delta"])!=(old,new,new-old):
        raise ValueError("QC totals mismatch")
    if actual!=expected or len(research_data["rows"])!=len(expected):
        raise ValueError("QC row mismatch")
    if (plan_data["input_sha256"]!=research_sha or plan_data["delta"]!=new-old or
        [r["sku"] for r in plan_data["checks"]]!=ordered or
        [r["delta"] for r in plan_data["checks"]]!=[expected[k] for k in ordered] or
        plan_data["external_action"]!="none"):
        raise ValueError("QC handoff mismatch")
    return {"role":"quality","verdict":"PASS","research_sha256":research_sha,"planner_sha256":plan_sha,
            "independent_totals":{"old":old,"new":new,"delta":new-old},
            "checked_rows":len(expected),"external_action":"none"}
def core(root,cmd,goal=None,*args):
    argv=[sys.executable,"-B","-S",str(CORE_ROOT/"agent.py"),cmd]
    if cmd!="init":argv.extend([PROJECT,goal] if goal else [PROJECT])
    p=subprocess.run(argv+list(args),cwd=root,capture_output=True,timeout=15)
    if p.returncode:
        try: reason=json.loads(p.stderr)["error"]
        except (ValueError,KeyError,TypeError): reason="unconfirmed local core process"
        raise ValueError("core "+cmd+": "+reason)
    return json.loads(p.stdout)
def safe_root(raw,create=False):
    p=pathlib.Path(raw)
    if not p.is_absolute() or not p.name.startswith("agent-demo-roles-") or p.parent.resolve()!=p.parent:
        raise ValueError("new canonical absolute workspace named agent-demo-roles-* required")
    if create:p.mkdir(mode=0o700,exist_ok=False)
    info=p.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o700 or info.st_uid!=os.getuid():
        raise ValueError("private isolated directory required")
    return p
@contextlib.contextmanager
def lock(root,create=False):
    fd=os.open(root,DIR)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        if create:
            f=os.open("role.marker",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            with os.fdopen(f,"wb") as s:s.write(MARK);s.flush();os.fsync(s.fileno())
        f=os.open("role.marker",os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
        with os.fdopen(f,"rb") as stream:
            regular(os.fstat(f))
            if stream.read(100)!=MARK: raise ValueError("not synthetic role workspace")
        yield fd
    finally: os.close(fd)
def readback(root_fd,root,role,expected):
    proof=core(root,"verify",role)
    if proof["sha256"]!=h(expected) or proof["bytes"]!=len(expected.encode()):raise ValueError("upstream proof mismatch")
    fd=os.open(".agent-core",DIR,dir_fd=root_fd)
    try:
        project=os.open("p-"+PROJECT,DIR,dir_fd=fd)
        try: actual=read_file(project,Action("inspect",role+".txt",expected))
        finally:os.close(project)
    finally:os.close(fd)
    if actual!=expected.encode() or hashlib.sha256(actual).hexdigest()!=proof["sha256"]:
        raise ValueError("upstream artifact changed after verify")
    return json.loads(actual),proof
def next_content(role,parts):
    if role=="research":return canonical(research())
    if role=="planner":return canonical(planner(parts[0][0],parts[0][1]["sha256"]))
    return canonical(quality(parts[0][0],parts[0][1]["sha256"],parts[1][0],parts[1][1]["sha256"]))
def inspect(root_fd,root):
    existing={g["goal"]:g for g in core(root,"list")}
    if set(existing)-set(ROLE_ORDER):raise ValueError("unexpected goal")
    if set(existing)!=set(ROLE_ORDER[:len(existing)]):raise ValueError("non-prefix role ledger")
    stages=[];parts=[];candidate=None;blocked=False
    for role in ROLE_ORDER:
        g=existing.get(role)
        record={"role":role,"label":LABELS[role],"created":g is not None}
        if blocked:
            record["state"]="held_by_dependency";stages.append(record);continue
        expected=next_content(role,parts)
        if not g:
            record.update(state="ready_for_handoff")
            candidate=(role,expected,"create");blocked=True;stages.append(record);continue
        if (g["project"]!=PROJECT or g["path"]!=role+".txt" or g["expected"]!=expected or g["max_actions"]!=2):
            record.update(state="contract_invalid",reason="role contract mismatch")
            blocked=True;stages.append(record);continue
        record.update(state=g["status"],used=g["used"],attempts=[x["attempts"] for x in g["tasks"]],
                      reason=next((x["reason"] for x in g["tasks"] if x["reason"]),None))
        if g["status"]=="succeeded":
            try:
                data,proof=readback(root_fd,root,role,expected)
                record.update(proof=proof,result=data)
                parts.append((data,proof))
            except (ValueError,OSError) as e:
                record.update(state="proof_invalid",reason=str(e))
                blocked=True
        elif g["status"]=="awaiting_approval":
            record.update(approval_hash=g["tasks"][0]["action_hash"],preview=expected);blocked=True
        elif g["status"] in ("queued","running","verification"):
            candidate=(role,expected,"run");blocked=True
        else: blocked=True
        stages.append(record)
    return {"synthetic":True,"roles_are_deterministic_functions":True,"provider":"MockProvider only",
            "roles":stages,"workflow_complete":all(r["state"]=="succeeded" and "proof" in r for r in stages)},candidate
def main():
    os.umask(0o077);p=argparse.ArgumentParser()
    p.add_argument("--workspace",required=True)
    sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("init","status","advance","history"):sub.add_parser(cmd)
    a=sub.add_parser("approve");a.add_argument("role",choices=ROLE_ORDER);a.add_argument("hash");a.add_argument("--event-id",required=True)
    args=p.parse_args();root=safe_root(args.workspace,args.cmd=="init")
    with lock(root,args.cmd=="init") as fd:
        if args.cmd=="init":
            core(root,"init")
            core(root,"create","research","--path","research.txt","--text",canonical(research()))
        status,candidate=inspect(fd,root)
        if args.cmd=="advance" and candidate:
            role,text,action=candidate
            if action=="create":core(root,"create",role,"--path",role+".txt","--text",text)
            else:core(root,"run",role)
            status,candidate=inspect(fd,root)
        elif args.cmd=="approve":
            r=next(x for x in status["roles"] if x["role"]==args.role)
            # Identical replay is permitted only by the core; changed/held roles cannot be approved.
            if r["state"]=="held_by_dependency" or r["state"] in ("proof_invalid","contract_invalid"):
                raise ValueError("dependency or role invalid")
            core(root,"approve",args.role,args.hash,"--event-id",args.event_id)
            status,candidate=inspect(fd,root)
        elif args.cmd=="history":
            return {"status":status,"events":{r["role"]:core(root,"events",r["role"]) for r in status["roles"] if r["created"]}}
        return status
if __name__=="__main__":
    try:print(json.dumps(main(),ensure_ascii=False,indent=2))
    except (ValueError,OSError,subprocess.TimeoutExpired) as e:
        print(json.dumps({"error":str(e)}),file=sys.stderr);sys.exit(2)
