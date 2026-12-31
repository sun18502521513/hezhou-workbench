"""Standalone, synthetic, offline daily task demonstration on an isolated new ledger."""
import argparse, contextlib, fcntl, hashlib, json, os, pathlib, sqlite3, stat, subprocess, sys
from collections import Counter
from decimal import Decimal
HERE = pathlib.Path(__file__).resolve().parent
P = "personal-demo"
ROWS = (("breakfast","food","18.00"),("metro","travel","4.00"),
        ("lunch","food","32.50"),("book","learning","29.90"),("refund","food","-8.00"))
CATEGORY = Counter()
for _, category, amount in ROWS: CATEGORY[category] += Decimal(amount)
TOTAL=sum(CATEGORY.values(),Decimal(0))
JOBS = {
    "daily-total": ("daily-total.txt", f"SIMULATED personal daily expenses\nEntries: {len(ROWS)}\nNet total: CNY {TOTAL:.2f}\n"),
    "category-view": ("category-view.txt", "SIMULATED categories\n"+"\n".join(f"{k}: CNY {v:.2f}" for k,v in sorted(CATEGORY.items()))+"\n"),
    "refund-check": ("refund-check.txt", "SIMULATED review\nRefund: CNY -8.00\nCheck receipt before accounting. No real payment or actual data.\n")
}
TERM={"succeeded","failed","blocked","cancelled"}
def core(root,cmd,goal=None,*args):
    argv=[sys.executable,"-B","-S",str(HERE/"agent.py"),cmd]
    if cmd!="init": argv.extend([P,goal] if goal else [P])
    p=subprocess.run(argv+list(args),cwd=root,capture_output=True,timeout=10)
    if p.returncode:
        try: reason=json.loads(p.stderr)["error"]
        except (ValueError,KeyError,TypeError): reason="core process ended without confirmed JSON"
        raise ValueError("core "+cmd+": "+reason)
    return json.loads(p.stdout)
def safe_root(raw,create=False):
    p=pathlib.Path(raw)
    if not p.is_absolute() or p.name.startswith("agent-demo-") is False:
        raise ValueError("new absolute workspace name must begin agent-demo-")
    if p.parent.resolve()!=p.parent:
        raise ValueError("workspace parent must be canonical")
    if create: p.mkdir(mode=0o700,exist_ok=False)
    info=p.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)!=0o700:
        raise ValueError("private, real workspace required")
    return p
@contextlib.contextmanager
def queue_db(root,create=False):
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        path=root/"demo-queue.sqlite"
        if create:
            # Exclusive creation, never open existing ledger.
            marker=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600); os.close(marker)
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid():
            raise ValueError("queue database is not a private regular file")
        db=sqlite3.connect(path)
        try:
            db.execute("PRAGMA synchronous=FULL")
            if create:
                db.execute("CREATE TABLE settings(id INTEGER PRIMARY KEY CHECK(id=1), magic TEXT, paused INTEGER, ready INTEGER)")
                db.execute("CREATE TABLE history(seq INTEGER PRIMARY KEY, action TEXT, goal TEXT, outcome TEXT)")
                db.execute("INSERT INTO settings VALUES(1,'synthetic-expenses-v1',0,0)")
                db.commit()
            row=db.execute("SELECT magic,paused,ready FROM settings WHERE id=1").fetchone()
            if not row or row[0]!="synthetic-expenses-v1" or (not create and not row[2]):
                raise ValueError("not initialized synthetic queue")
            yield db
        finally: db.close()
    finally: os.close(fd)
def add_event(db,what,goal,outcome):
    db.execute("INSERT INTO history(action,goal,outcome) VALUES(?,?,?)",(what,goal,outcome))
def check_goal(goal):
    if goal not in JOBS: raise ValueError("unknown synthetic goal")
    return goal
def checked_goal(root,key):
    g=core(root,"status",key)
    path,preview=JOBS[key]
    if (g["project"]!=P or g["goal"]!=key or g["path"]!=path or g["expected"]!=preview
            or g["max_actions"]!=2):
        raise ValueError("synthetic goal contract changed; do not run or approve")
    return g
def status(root,db):
    paused=bool(db.execute("SELECT paused FROM settings WHERE id=1").fetchone()[0])
    jobs=[]
    for key,(path,preview) in JOBS.items():
        g=checked_goal(root,key)
        row={"goal":key,"state":g["status"],"used":g["used"],"max_actions":g["max_actions"],
             "reason":next((t["reason"] for t in g["tasks"] if t["reason"]),None),
             "attempts":[t["attempts"] for t in g["tasks"]],
             "artifact_path":".agent-core/p-personal-demo/"+path}
        if g["status"]=="awaiting_approval":
            row["approval_hash"]=g["tasks"][0]["action_hash"]
            row["preview"]=preview
        if g["status"]=="succeeded":
            try:
                proof=core(root,"verify",key)
                if proof["sha256"]!=hashlib.sha256(preview.encode()).hexdigest(): raise ValueError("unexpected report proof")
                row["verified"]=proof
            except (ValueError,OSError,subprocess.TimeoutExpired):
                row["state"]="verification_failed"
                row["reason"]="previous success no longer verifiable; no automatic rewrite"
        jobs.append(row)
    return {"paused":paused,"synthetic":True,"provider":"MockProvider only",
            "jobs":jobs,"counts":dict(Counter(x["state"] for x in jobs))}
def runnable(g):
    return g["state"] in ("queued","running","verification")
def tick(root,db):
    s=status(root,db)
    if s["paused"]: return {"outcome":"paused","status":s}
    for row in s["jobs"]:
        if not runnable(row): continue
        key=row["goal"]
        try:
            result=core(root,"run",key)
            outcome=result["status"]
        except (ValueError,subprocess.TimeoutExpired):
            outcome="unconfirmed; inspect next invocation, no forced retry"
        with db: add_event(db,"tick",key,outcome)
        return {"outcome":outcome,"goal":key,"status":status(root,db)}
    return {"outcome":"idle; waiting for approval or terminal","status":s}
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description="Synthetic offline daily queue; no external operations")
    p.add_argument("--workspace",required=True)
    sub=p.add_subparsers(dest="cmd",required=True)
    for n in ("init","status","tick","work","pause","resume","history"): sub.add_parser(n)
    for n in ("approve","deny","cancel"):
        a=sub.add_parser(n); a.add_argument("goal")
        if n!="cancel":
            a.add_argument("hash"); a.add_argument("--event-id",required=True)
    a=p.parse_args()
    root=safe_root(a.workspace,create=a.cmd=="init")
    with queue_db(root,create=a.cmd=="init") as db:
        if a.cmd=="init":
            core(root,"init")
            for key,(path,content) in JOBS.items():
                core(root,"create",key,"--path",path,"--text",content)
            with db:
                db.execute("UPDATE settings SET ready=1 WHERE id=1")
                add_event(db,"init",None,"three synthetic goals")
        elif a.cmd in ("pause","resume"):
            with db:
                db.execute("UPDATE settings SET paused=? WHERE id=1",(int(a.cmd=="pause"),))
                add_event(db,a.cmd,None,"scheduler policy changed")
        elif a.cmd in ("approve","deny","cancel"):
            key=check_goal(a.goal)
            checked_goal(root,key)
            opts=[] if a.cmd=="cancel" else [a.hash,"--event-id",a.event_id]
            result=core(root,a.cmd,key,*opts)
            with db: add_event(db,a.cmd,key,result["status"])
        elif a.cmd=="tick": return tick(root,db)
        elif a.cmd=="work":
            rounds=[]
            # Bounded: one attempt per currently runnable goal; never busy-spin.
            for _ in JOBS:
                result=tick(root,db)
                rounds.append({k:v for k,v in result.items() if k!="status"})
                if result["outcome"].startswith(("idle","paused","unconfirmed")): break
            return {"rounds":rounds,"status":status(root,db)}
        elif a.cmd=="history":
            return {"scheduler_events":[dict(zip(("seq","action","goal","outcome"),r)) for r in db.execute("SELECT * FROM history ORDER BY seq")],
                    "core_events":{k:core(root,"events",k) for k in JOBS}}
        return status(root,db)
if __name__=="__main__":
    try: print(json.dumps(main(),ensure_ascii=False,indent=2))
    except (ValueError,OSError,sqlite3.Error,subprocess.TimeoutExpired) as e:
        print(json.dumps({"error":str(e)},ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
