"""Run actual local synthetic role collaboration; approvals are from a simulated test actor."""
import json,pathlib,tempfile
from test_role_workflow import command,role,approve
from role_workflow import ROLE_ORDER
with tempfile.TemporaryDirectory() as td:
    w=pathlib.Path(td).resolve()/"agent-demo-roles-proof"
    s=command(w,"init"); timeline=[]
    def states(label,s):
        timeline.append({"step":label,"roles":{r["role"]:r["state"] for r in s["roles"]}})
    states("init",s)
    for n in ROLE_ORDER:
        s=command(w,"advance");states(n+"-advance",s)
        if role(s,n)["state"]=="queued":
            s=command(w,"advance");states(n+"-approval-ready",s)
        s=approve(w,s,n);states(n+"-synthetic-explicit-approval",s)
        s=command(w,"advance");states(n+"-verified",s)
    assert s["workflow_complete"]
    before=command(w,"history")
    replay=command(w,"advance")
    assert before==command(w,"history") and replay==s
    print(json.dumps({"scenario":"synthetic quote difference and review","approval_actor":"simulated test user",
                      "timeline":timeline,"final":s,"total_local_actions":sum(x["used"] for x in s["roles"]),
                      "replay_unchanged":True},ensure_ascii=False,indent=2))
