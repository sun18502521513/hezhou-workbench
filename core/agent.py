"""Single-host, single-writer Agent-Core CLI."""
import argparse
import fcntl
import json
import os
import sqlite3
import secrets
import sys
import time
from contextlib import contextmanager

from local_tools import (Action, DIR, ROOT, Executor, LocalExecutor, MockProvider, Provider, Unsafe,
                         identifier, identity, regular, sandbox, verify)

SCHEMA = """
CREATE TABLE IF NOT EXISTS goals(
 project TEXT, goal TEXT, objective TEXT, path TEXT, expected TEXT, directory TEXT,
 max_actions INTEGER, used INTEGER DEFAULT 0, deadline INTEGER, not_before INTEGER,
 PRIMARY KEY(project,goal), UNIQUE(project,path));
CREATE TABLE IF NOT EXISTS tasks(
 project TEXT, goal TEXT, task TEXT, dependency TEXT, tool TEXT, action_hash TEXT,
 state TEXT DEFAULT 'queued', attempts INTEGER DEFAULT 0, reason TEXT,
 decision TEXT, approved_hash TEXT, expires INTEGER, evidence TEXT,
 PRIMARY KEY(project,goal,task), UNIQUE(project,action_hash));
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, goal TEXT, task TEXT,
 type TEXT, occurred REAL, detail TEXT, event_id TEXT, UNIQUE(project,event_id));
CREATE TABLE IF NOT EXISTS executions(
 project TEXT, goal TEXT, task TEXT, adapter TEXT, usage INTEGER, outcome TEXT,
 PRIMARY KEY(project,goal,task));
CREATE TABLE IF NOT EXISTS staging(
 project TEXT, goal TEXT, task TEXT, name TEXT NOT NULL, inode TEXT,
 PRIMARY KEY(project,goal,task));
"""
KEY = " WHERE project=? AND goal=?"
TASK = KEY + " AND task=?"
TERMINAL = {"succeeded", "blocked", "failed", "cancelled"}


@contextmanager
def database(init):
    if init:
        try:
            os.mkdir(ROOT, 0o700)
        except FileExistsError:
            pass
    root = os.open(ROOT, DIR)
    try:
        fcntl.flock(root, fcntl.LOCK_EX)
        for suffix in ("", "-wal", "-shm", "-journal"):
            try:
                regular(os.stat("state.db" + suffix, dir_fd=root, follow_symlinks=False))
            except FileNotFoundError:
                if not init and not suffix:
                    raise ValueError("run init first")
        db = sqlite3.connect(ROOT + "/state.db")
        try:
            db.row_factory = lambda cur, row: dict(zip((c[0] for c in cur.description), row))
            db.execute("PRAGMA temp_store=MEMORY")
            db.execute("PRAGMA synchronous=FULL")
            if init:
                db.executescript(SCHEMA)
            yield root, db
        finally:
            db.close()
    finally:
        os.close(root)


def event(db, key, kind, detail=None, event_id=None):
    db.execute("INSERT INTO events(project,goal,task,type,occurred,detail,event_id) "
               "VALUES (?,?,?,?,?,?,?)", (*key, kind, time.time(), detail, event_id))


def transition(db, key, state, reason=None, evidence=None):
    db.execute("UPDATE tasks SET state=?,reason=?,evidence=?" + TASK,
               (state, reason, json.dumps(evidence) if evidence else None, *key))
    event(db, key, state, reason)


def snapshot(db, scope):
    goal = db.execute("SELECT * FROM goals" + KEY, scope).fetchone()
    if not goal:
        raise ValueError("unknown goal")
    tasks = db.execute("SELECT * FROM tasks" + KEY + " ORDER BY task='inspect'", scope).fetchall()
    if [t["task"] for t in tasks] != ["write", "inspect"]:
        raise Unsafe("invalid plan")
    for t in tasks:
        if t["evidence"]:
            t["evidence"] = json.loads(t["evidence"])
    goal["tasks"] = tasks
    goal["status"] = next((t["state"] for t in tasks if t["state"] != "succeeded"), "succeeded")
    if goal["status"] == "queued" and time.time() < goal["not_before"]:
        goal["status"] = "waiting"
    goal["executions"] = db.execute("SELECT * FROM executions" + KEY + " ORDER BY task='inspect'", scope).fetchall()
    return goal


def create(root, db, scope, args, provider: Provider):
    if args.max_actions < 0 or args.not_before < 0:
        raise ValueError("negative budget or time")
    plan = provider.plan(args.path, args.text)
    if plan != (Action("write", args.path, args.text), Action("inspect", args.path, args.text)):
        raise Unsafe("unexpected plan")
    hashes = [a.key(*scope) for a in plan]
    values = dict(objective=args.objective, path=args.path, expected=args.text,
                  max_actions=args.max_actions, deadline=args.deadline, not_before=args.not_before)
    old = db.execute("SELECT * FROM goals" + KEY, scope).fetchone()
    if old:
        if any(old[k] != v for k, v in values.items()):
            raise ValueError("goal id conflict")
        return
    with sandbox(root, scope[0]) as fd, db:
        directory = identity(fd)
        if db.execute("SELECT 1 FROM goals WHERE project=? AND directory<>?",
                      (scope[0], directory)).fetchone():
            raise Unsafe("project directory changed")
        db.execute("INSERT INTO goals(project,goal,objective,path,expected,max_actions,"
                   "deadline,not_before,directory) VALUES(?,?,?,?,?,?,?,?,?)",
                   (*scope, *values.values(), directory))
        for action, h, dep in zip(plan, hashes, (None, "write")):
            key = (*scope, action.tool)
            db.execute("INSERT INTO tasks(project,goal,task,dependency,tool,action_hash) "
                       "VALUES(?,?,?,?,?,?)", (*key, dep, action.tool, h))
            event(db, key, "queued", h)


def checked_action(g, t):
    action = Action(t["tool"], g["path"], g["expected"])
    h = action.key(g["project"], g["goal"])
    dep = None if t["task"] == "write" else "write"
    if t["task"] != action.tool or t["dependency"] != dep or t["action_hash"] != h:
        raise Unsafe("action or dependency mismatch")
    return action


def decide(db, scope, args):
    key = (*scope, "write")
    decision = args.command
    detail = json.dumps([args.hash, args.ttl])
    if args.event_id is not None:
        identifier(args.event_id)
        prior = db.execute("SELECT * FROM events WHERE project=? AND event_id=?",
                           (scope[0], args.event_id)).fetchone()
        if prior:
            if (prior["goal"], prior["type"], prior["detail"]) != (scope[1], decision, detail):
                raise ValueError("event id conflict")
            return
    g = snapshot(db, scope)
    t = g["tasks"][0]
    checked_action(g, t)
    if t["state"] != "awaiting_approval" or args.hash != t["action_hash"]:
        raise ValueError("no matching pending approval")
    if not 1 <= args.ttl <= 86400:
        raise ValueError("ttl must be 1..86400 seconds")
    expiry = time.time() + args.ttl if decision == "approve" else None
    with db:
        db.execute("UPDATE tasks SET decision=?,approved_hash=?,expires=?" + TASK,
                   (decision, args.hash if expiry else None, expiry, *key))
        event(db, key, decision, detail, args.event_id)
        if expiry:
            transition(db, key, "queued")
        else:
            transition(db, key, "blocked", "denied")


def authorize(g, t):
    now = time.time()
    if g["deadline"] is not None and now >= g["deadline"]:
        raise Unsafe("deadline reached")
    if t["task"] == "write":
        if t["decision"] != "approve" or t["approved_hash"] != t["action_hash"]:
            raise Unsafe("approval mismatch")
        if not t["expires"] or now >= t["expires"]:
            raise Unsafe("approval expired")


def reserve(root, db, scope, g, action, key, adapter):
    if action.tool == "write":
        with sandbox(root, scope[0], g["directory"]) as fd:
            try:
                os.stat(action.path, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise Unsafe("destination already exists")
    # Commit the charge and intent before crossing the filesystem boundary.
    with db:
        db.execute("UPDATE goals SET used=used+1" + KEY, scope)
        db.execute("UPDATE tasks SET attempts=attempts+1" + TASK, key)
        db.execute("INSERT INTO executions VALUES(?,?,?,?,1,'pending')", (*key, adapter))
        if action.tool == "write" and adapter == "LocalExecutor":
            db.execute("INSERT INTO staging VALUES(?,?,?,?,NULL)", (*key, ".agent-stage-" + secrets.token_hex(24)))
        transition(db, key, "running")


def configure_staging(db, key, executor):
    record = db.execute("SELECT name,inode FROM staging" + TASK, key).fetchone()
    if not record:
        raise Unsafe("unknown staging reservation")
    def remember(inode):
        with db:
            db.execute("UPDATE staging SET inode=?" + TASK, (inode,*key))
    executor.configure_stage(record["name"], record["inode"], remember)


def check_recovery(db, key, state, adapter):
    record = db.execute("SELECT * FROM executions" + TASK, key).fetchone()
    allowed = {"pending"}
    if state == "verification":
        allowed = {"written", "found_on_restart"} if key[2] == "write" else {"inspected"}
    if (not record or record["adapter"] != adapter or adapter != "LocalExecutor"
            or record["outcome"] not in allowed):
        raise Unsafe("unknown execution outcome")


def run(root, db, scope, fault, executor: Executor):
    adapter = type(executor).__name__
    while True:
        g = snapshot(db, scope)
        if g["status"] in TERMINAL:
            return
        t = next(t for t in g["tasks"] if t["state"] != "succeeded")
        key = (*scope, t["task"])
        try:
            action = checked_action(g, t)
            if action.tool == "inspect":
                previous = g["tasks"][0]
                checked_action(g, previous)
                if previous["state"] != "succeeded" or not previous["evidence"]:
                    raise Unsafe("unverified dependency")
            state = t["state"]
            if state not in ("queued", "running", "verification", "awaiting_approval"):
                raise Unsafe("unknown outcome")
            if state == "queued":
                if g["deadline"] is not None and time.time() >= g["deadline"]:
                    raise Unsafe("deadline reached")
                if g["status"] == "waiting":
                    return
                if g["used"] >= g["max_actions"]:
                    raise Unsafe("budget exhausted")
                if action.tool == "write" and not t["decision"]:
                    with db:
                        transition(db, key, "running", "approval check")
                        transition(db, key, "awaiting_approval")
                    return
                authorize(g, t)
                reserve(root, db, scope, g, action, key, adapter)
            elif state == "awaiting_approval":
                return
            else:
                check_recovery(db, key, state, adapter)
            if state != "verification":
                with sandbox(root, scope[0], g["directory"]) as fd:
                    authorize(g, t)
                    if fault == "before" and action.tool == "write":
                        os._exit(81)
                    if action.tool == "write" and adapter == "LocalExecutor":
                        configure_staging(db, key, executor)
                    result = executor.execute(fd, action, state == "running")
                    if fault == "after" and action.tool == "write":
                        os._exit(82)
                with db:
                    db.execute("UPDATE executions SET outcome=?" + TASK, (result, *key))
                    transition(db, key, "verification")
                if fault == "verify" and action.tool == "write":
                    os._exit(83)
            evidence = verify(root, scope[0], g["directory"], action)
            with db:
                transition(db, key, "succeeded", evidence=evidence)
        except (ValueError, OSError) as exc:
            with db:
                db.execute("UPDATE executions SET outcome='unconfirmed'" + TASK +
                           " AND outcome='pending' AND adapter='LocalExecutor'", key)
                transition(db, key, "blocked" if isinstance(exc, Unsafe) else "failed", str(exc))
            return


def parse():
    parser = argparse.ArgumentParser(description="Agent-Core local MockProvider")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    for name in ("create", "list", "run", "status", "events", "approve", "deny", "cancel", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("project")
        if name != "list":
            sub.add_argument("goal")
        if name == "create":
            sub.add_argument("--objective", default="Write and inspect exact UTF-8 text")
            sub.add_argument("--path", default="result.txt")
            sub.add_argument("--text", default="Hello Agent-Core")
            sub.add_argument("--max-actions", type=int, default=2)
            sub.add_argument("--deadline", type=int, help="Unix seconds")
            sub.add_argument("--not-before", type=int, default=0, help="Unix seconds")
        if name in ("approve", "deny"):
            sub.add_argument("hash")
            sub.add_argument("--ttl", type=int, default=300)
            sub.add_argument("--event-id")
        if name == "run":
            sub.add_argument("--fault", choices=["before", "after", "verify"],
                             help="test only: terminate this process at write boundary")
    return parser.parse_args()


def main(args):
    cmd = args.command
    os.umask(0o077)
    with database(cmd == "init") as (root, db):
        if cmd == "init":
            return {"provider": "MockProvider", "root": ROOT}
        p = identifier(args.project)
        if cmd == "list":
            return [snapshot(db, (p, row["goal"])) for row in
                    db.execute("SELECT goal FROM goals WHERE project=? ORDER BY goal", (p,))]
        scope = (p, identifier(args.goal))
        if cmd == "create":
            create(root, db, scope, args, MockProvider())
        elif cmd == "run":
            run(root, db, scope, args.fault, LocalExecutor())
        elif cmd in ("approve", "deny"):
            decide(db, scope, args)
        elif cmd == "events":
            snapshot(db, scope)
            return db.execute("SELECT * FROM events" + KEY + " ORDER BY seq", scope).fetchall()
        elif cmd == "cancel":
            g = snapshot(db, scope)
            if g["status"] in ("running", "verification"):
                raise ValueError("run to reconcile first")
            if g["status"] not in TERMINAL:
                with db:
                    for t in g["tasks"]:
                        if t["state"] != "succeeded":
                            transition(db, (*scope, t["task"]), "cancelled")
        elif cmd == "verify":
            g = snapshot(db, scope)
            return verify(root, p, g["directory"], checked_action(g, g["tasks"][0]))
        return snapshot(db, scope)


if __name__ == "__main__":
    try:
        print(json.dumps(main(parse()), ensure_ascii=False, indent=2))
    except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(2)
