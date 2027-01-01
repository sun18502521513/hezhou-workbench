"""Actual anonymous-source first start, collision, preview, restart, separate old root.
Uses local-only isolated Chrome. No login inspection, model, approval or external task."""
import argparse,base64,hashlib,json,os,pathlib,re,signal,socket,subprocess,tempfile,time,urllib.request
import websocket
p=argparse.ArgumentParser()
p.add_argument("new_source",type=pathlib.Path);p.add_argument("old_source",type=pathlib.Path)
p.add_argument("output",type=pathlib.Path);p.add_argument("--fixed",action="store_true")
a=p.parse_args();new=a.new_source.resolve();old=a.old_source.resolve();out=a.output.resolve();out.mkdir(mode=0o700,parents=True,exist_ok=True)
assert not (new/"runs").exists() and not (old/"runs").exists()
checks={}; process=[]; c=ws=None
def free():
 with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def opener():return urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(port):return json.load(opener().open("http://127.0.0.1:"+str(port)+"/api/status",timeout=1))
def port_closed(port):
 for _ in range(40):
  with socket.socket() as s:
   if s.connect_ex(("127.0.0.1",port))!=0:return True
  time.sleep(.1)
 return False
def start(root,port,env):
 p=subprocess.Popen(["/bin/bash","核舟公开文档.command","--port",str(port),"--no-open"],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
 process.append((p,port));then=time.monotonic()
 for _ in range(100):
  try:return p,get(port),int((time.monotonic()-then)*1000)
  except Exception:time.sleep(.1)
 raise RuntimeError("local start not ready")
def stop(p,port):
 if p.poll() is None:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=10)
 if not port_closed(port):raise RuntimeError("test port remains open")
def no_dispatch(root):return not any(x for name in ("started.json","model-result.json","approved.json") for x in (root/"runs").rglob(name))
with tempfile.TemporaryDirectory(prefix="hezhou-first-download-") as td:
 root=pathlib.Path(td);home=root/"home";home.mkdir(mode=0o700);env=dict(os.environ,HOME=str(home))
 port_old,port_new=free(),free()
 if a.fixed:
  for _ in range(30):
   alt=port_old+1 if port_old<65535 else port_old-1
   with socket.socket() as probe:
    try:probe.bind(("127.0.0.1",alt));port_new=alt;break
    except OSError:port_old=free()
  else:raise RuntimeError("cannot reserve a safe diagnostic port")
 else:
  while port_new==port_old:port_new=free()
 try:
  old_proc,old_state,old_ms=start(old,port_old,env)
  checks["old_isolated_empty"]=old_state["managed"] and old_state["state"] is None
  fail=subprocess.run(["/bin/bash","核舟公开文档.command","--port",str(port_old),"--no-open"],cwd=new,env=env,capture_output=True,text=True,timeout=12)
  diagnostic=fail.stdout+fail.stderr
  checks["real_conflict_fails_safely"]=fail.returncode==1 and "已被占用" in diagnostic and not (new/"runs").exists()
  checks["old_service_survives_collision"]=get(port_old)["state"] is None and old_proc.poll() is None
  checks["diagnosis_and_readme_"+("give_port_command" if a.fixed else "lack_port_command")]=("--port" in diagnostic and "bash 核舟公开文档.command --port" in (new/"README.md").read_text()) if a.fixed else ("--port" not in diagnostic and "--port" not in (new/"README.md").read_text())
  if a.fixed:
   suggested=re.search(r"bash 核舟公开文档\.command --port (\d+)",diagnostic)
   assert suggested and int(suggested.group(1))==port_new
  (out/"collision-output.txt").write_text(diagnostic)
  new_proc,initial,boot_ms=start(new,port_new,env)
  checks["new_root_independent_empty"]=initial["managed"] and initial["state"] is None and initial["session_id"]=="public-doc" and initial["token"]!=old_state["token"]
  dbg=free();url="http://127.0.0.1:"+str(port_new)
  c=subprocess.Popen(["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome","--headless=new","--disable-gpu","--no-first-run","--no-default-browser-check","--disable-background-networking","--disable-component-update","--disable-sync","--no-proxy-server","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost","--remote-debugging-address=127.0.0.1",f"--remote-debugging-port={dbg}","--remote-allow-origins=*",f"--user-data-dir={root}/chrome","about:blank"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
  for _ in range(100):
   try:tabs=json.load(opener().open(f"http://127.0.0.1:{dbg}/json",timeout=1));break
   except Exception:time.sleep(.1)
  else:raise RuntimeError("isolated browser not ready")
  ws=websocket.create_connection(tabs[0]["webSocketDebuggerUrl"],timeout=20,suppress_origin=True);seq=0
  def cmd(method,params={}):
   global seq
   seq+=1;i=seq;ws.send(json.dumps({"id":i,"method":method,"params":params}))
   while True:
    x=json.loads(ws.recv())
    if x.get("id")==i:
     if "error" in x:raise RuntimeError(x)
     return x.get("result",{})
  def js(x):return cmd("Runtime.evaluate",{"expression":x,"returnByValue":True})["result"].get("value")
  def wait(x):
   until=time.monotonic()+15
   while time.monotonic()<until:
    if js(x):return
    time.sleep(.1)
   raise RuntimeError("UI wait failed "+x)
  def click(sel):
   cmd("Runtime.evaluate",{"expression":f"document.querySelector({json.dumps(sel)}).scrollIntoView({{block:'center'}})"})
   x,y=js(f"(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()")
   for t in ("mousePressed","mouseReleased"):cmd("Input.dispatchMouseEvent",{"type":t,"x":x,"y":y,"button":"left","clickCount":1})
  def shot(name):(out/name).write_bytes(base64.b64decode(cmd("Page.captureScreenshot",{"format":"png","captureBeyondViewport":False})["data"]))
  cmd("Page.enable");cmd("Emulation.setDeviceMetricsOverride",{"width":1440,"height":900,"deviceScaleFactor":1,"mobile":False});cmd("Page.navigate",{"url":url});wait('$("notice").textContent==="状态已读取。"')
  checks["initial_ui_no_user_account_required"]=js('!$("example").disabled && $("advance").disabled')
  shot("01-fresh-start.png")
  start_ui=time.monotonic();click("#create");wait('$("notice").textContent.includes("未向服务发送")')
  checks["blank_error_clear_and_editable"]=get(port_new)["state"] is None and js('!$("source").disabled&&!$("text").disabled')
  click("#example");checks["example_local_only"]=get(port_new)["state"] is None and js('$("text").value.length===100 && $("source").value.endsWith("/json.html")')
  shot("02-example.png")
  example=js('$("text").value');source=js('$("source").value')
  click("#create");wait('$("notice").textContent==="操作完成：preview"')
  first=get(port_new);state=first["state"]
  checks["genuine_first_preview_no_model"]=state["phase"]=="preview" and state["text"]==example and state["source_url"]==source and len(state["input_hash"])==64 and js('!$("send-check").checked && $("advance").disabled')
  flow_ms=int((time.monotonic()-start_ui)*1000)
  shot("03-preview.png")
  click("#new-session-check");click("#new-session");wait('$("notice").textContent==="操作完成：空白会话"')
  second=get(port_new)
  checks["next_task_new_empty_no_implicit_consent"]=second["session_id"]!=first["session_id"] and second["state"] is None and js('$("advance").disabled && !$("send-check").checked')
  js('$("session-list").value='+json.dumps(first["session_id"])+'; $("session-list").dispatchEvent(new Event("change",{bubbles:true}))')
  click("#open-session");wait('$("notice").textContent==="操作完成：preview"')
  reopened=get(port_new)
  checks["first_preview_available_after_new_session"]=reopened["state"]==state and reopened["session_id"]==first["session_id"]
  stop(new_proc,port_new);checks["new_stop_leaves_old_service_up"]=port_closed(port_new) and old_proc.poll() is None and get(port_old)["state"] is None
  new2,restored,restart_ms=start(new,port_new,env)
  checks["restart_restores_exact_preview"]=restored["state"]==state and restored["session_id"]==first["session_id"] and restored["token"]!=reopened["token"]
  click("#refresh");wait('$("notice").textContent==="状态已读取。"')
  checks["restart_ui_no_automatic_model"]=js('$("step2").getAttribute("aria-current")==="step"&&!$("send-check").checked&&$("advance").disabled')
  shot("04-restarted-preview.png")
  checks["zero_model_or_approval_records"]=no_dispatch(new) and no_dispatch(old)
  checks["old_source_no_new_preview"]=get(port_old)["state"] is None
 finally:
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  for proc,port in reversed(process):
   if proc.poll() is None:stop(proc,port)
  checks["all_controlled_ports_closed"]=port_closed(port_old) and port_closed(port_new)
summary={"checks":checks,"old_boot_ms":old_ms,"new_boot_ms":boot_ms,"automation_fill_preview_ms":flow_ms,"restart_ms":restart_ms}
(out/"checks.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n");print(json.dumps(summary,ensure_ascii=False,indent=2));assert all(checks.values()),checks
