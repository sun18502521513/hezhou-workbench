# coding: utf-8
"""Actual isolated Chrome and HTTP tests for local input guidance.
No user data, provider login, native call or approval; temporary registry only."""
import argparse,base64,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,urllib.error,uuid,shutil,os,signal,concurrent.futures
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent
arg=argparse.ArgumentParser();arg.add_argument('--baseline-assets',type=pathlib.Path);a=arg.parse_args()
baseline=a.baseline_assets is not None
if baseline:s.HERE=a.baseline_assets.resolve()
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
SHORT='G'*39;ASCII40='G'*40;ASCII500='G'*500
ZH400='字'*400;ZH999='字'*333;ZH1000='字'*333+'A';ZH1001='字'*333+'AB'
NFKC='G'*40+'，';COMBINED='G'*39+'e\u0301';PRECOMPOSED='G'*39+'é'
EMOJI='字'*40+'😀';MANY_LINES=('G'*10+'\n')*4+'G'*10
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=10).read())
def post(url,action,old,extra):
 d={'revision':old['revision'],'event_id':uuid.uuid4().hex,**extra};headers={'Origin':url,'Content-Type':'application/json','X-Workspace-Token':old['token']}
 if old.get('managed'):headers['X-Session-ID']=old['session_id']
 req=urllib.request.Request(url+'/api/'+action,data=json.dumps(d,ensure_ascii=False).encode(),headers=headers,method='POST')
 try:
  with opener.open(req,timeout=5) as r:return r.status,json.loads(r.read())
 except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
checks={};srv=th=None;c=ws=None;launch=None;launch_port=None;requests=[];original_post=s.Handler.do_POST;original_write=s.Handler.write;original_prepare=s.doc.prepare;original_get=s.Handler.do_GET;responses=[];get_requests=[]
def track(handler):
 requests.append(handler.path);return original_post(handler)
def track_get(handler):
 get_requests.append(handler.path);return original_get(handler)
def track_write(handler,code,body,content='application/json'):
 if handler.command=='POST':responses.append((handler.path,code))
 return original_write(handler,code,body,content)
def no_native(*args,**kw):raise AssertionError('model invocation forbidden in this test')
out=P/'qa-byte-fixed-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-byte-fixed-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs'
 for n in ('核舟公开文档.command','launcher.py','server.py','public_input_server.py','public_input.html','public_input.css','public_input.js','session_registry.py','report_delivery.py','receipt_view.py'):
  shutil.copy2(P/n,root/n)
 shutil.copytree(P/'core',root/'core',ignore=shutil.ignore_patterns('__pycache__','.agent-core'))
 try:
  s.Handler.do_POST=track;s.Handler.write=track_write;s.Handler.do_GET=track_get;s.doc.prepare=no_native
  srv=s.ManagedServer(0,runs);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{srv.server_port}';dbg=free()
  c=subprocess.Popen(['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-features=Translate,OptimizationHints','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost','--remote-debugging-address=127.0.0.1',f'--remote-debugging-port={dbg}','--remote-allow-origins=*',f'--user-data-dir={root}/chrome','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(100):
   try:tabs=get(f'http://127.0.0.1:{dbg}/json');break
   except Exception:time.sleep(.1)
  else:raise RuntimeError('isolated Chrome unavailable')
  ws=websocket.create_connection(tabs[0]['webSocketDebuggerUrl'],timeout=20,suppress_origin=True);seq=0
  def cmd(method,params={}):
   global seq
   seq+=1;i=seq;ws.send(json.dumps({'id':i,'method':method,'params':params}))
   while True:
    x=json.loads(ws.recv())
    if x.get('id')==i:
     if 'error' in x:raise RuntimeError(x)
     return x.get('result',{})
  def js(x):return cmd('Runtime.evaluate',{'expression':x,'returnByValue':True})['result'].get('value')
  def wait(x):
   end=time.monotonic()+15
   while time.monotonic()<end:
    if js(x):return
    time.sleep(.1)
   raise RuntimeError('UI wait failed: '+x+' '+str(js('document.body?.innerText'))[:300])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def type_text(sel,value):click(sel);cmd('Input.insertText',{'text':value})
  def fill(text):
   js('$("text").value=""')
   type_text('#text',text)
  def shot(name):(out/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  def ready():wait('$("notice").textContent==="状态已读取。"')
  def new_session():
   click('#new-session-check');click('#new-session');wait('$("notice").textContent==="操作完成：空白会话"');type_text('#source',SOURCE)
  def actual_preview(value):
   before=len(requests);click('#create');wait('$("notice").textContent==="操作完成：preview"');d=get(url+'/api/status');return d['state']['phase']=='preview' and d['state']['text']==value and len(requests)==before+1
  def step(action,extra={}):
   code,d=post(url,action,get(url+"/api/status"),extra)
   if code!=200:raise RuntimeError(f"unexpected HTTP {code} at {action}: {d.get('error')}")
   return d
  def raw(path=runs):return (path/"doc-sessions.json").read_bytes()
  def ops(path=runs):return len(json.loads(raw(path))["operations"])
  def change(target):js('$("session-list").value='+json.dumps(target)+'; $("session-list").dispatchEvent(new Event("change",{bubbles:true}))')
  def snap(name,sel):
   js('document.querySelector('+json.dumps(sel)+').scrollIntoView({block:"center"})');shot(name)
  first=step("new-session");a=first["session_id"]
  astate=step("create",{"source_url":SOURCE,"text":"Public Python Path documentation describes read text returning decoded file contents."})["state"]
  for _ in range(62):step("new-session")
  d=step("create",{"source_url":SOURCE,"text":"Public Python Path documentation explains that path objects represent filesystem paths, not file contents."})
  b=d["session_id"];bstate=d["state"]
  while ops()<468:
   target=b if d["session_id"]==a else a;d=step("open-session",{"target":target})
  target=b if d["session_id"]==a else a;before=raw();before_state=d["state"];before_session=d["session_id"];before_token=d["token"];before_revision=d["revision"]
  checks["old_failure_point_reached_without_corruption"]=ops()==468 and len(before)==65405 and d["registry_ok"] and d["capacity"]["bytes_used"]==65405
  checks["per_target_capacity_long_denied_short_allowed"]=target not in d["capacity"]["open_available"] and "public-doc" in d["capacity"]["open_available"]
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready()
  change(target)
  checks["UI_long_target_disabled_with_exact_byte_hint"]=js('$("open-session").disabled && $("session-capacity").textContent.includes("65405 / 65536") && $("session-capacity").textContent.includes("字节容量不足")')
  snap("01-byte-limit-long-disabled.png","#session-controls")
  # Real direct HTTP attempts do not write a byte or switch pointer/token.
  code,e=post(url,"open-session",d,{"target":target})
  now=get(url+"/api/status")
  checks["real_469th_rejected_before_write"]=code==400 and e["capacity_error"]=="byte_limit" and raw()==before and now["session_id"]==before_session and now["token"]==before_token and now["revision"]==before_revision and now["state"]==before_state
  # Forced DOM control simulates a stale indicator; only a typed receipt causes one GET.
  npost=len(requests);nget=len(get_requests);js('$("open-session").disabled=false');click("#open-session")
  wait('$("notice").textContent.includes("已重新核实当前状态")')
  checks["typed_byte_rejection_exact_one_POST_one_GET"]=len(requests)==npost+1 and responses[-1]==("/api/open-session",400) and len(get_requests)==nget+1
  checks["typed_byte_rejection_keeps_original_preview_no_unknown"]=js('$("verified").textContent!=="未知" && $("notice").textContent.includes("字节容量不足") && $("open-session").disabled') and raw()==before
  snap("02-byte-rejection-verified.png","#notice")
  (out/"registry-before-rejection.json").write_bytes(before);(out/"registry-after-rejection.json").write_bytes(raw())
  # Restart same exact runtime directory through the user's documented command.
  srv.shutdown();srv.server_close();th.join(3);srv=th=None
  launch_port=free();launch=subprocess.Popen(["/bin/bash","核舟公开文档.command","--port",str(launch_port),"--no-open"],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
  url=f"http://127.0.0.1:{launch_port}"
  for _ in range(100):
   try:restored=get(url+"/api/status");break
   except Exception:time.sleep(.1)
  else:raise RuntimeError("actual documented launch did not restore")
  checks["documented_launcher_restart_recovers_exact_hash"]=restored["registry_ok"] and restored["session_id"]==before_session and restored["state"]==before_state and restored["token"]!=before_token and raw()==before
  cmd("Page.navigate",{"url":url});ready();change("public-doc")
  checks["UI_short_target_remains_valid"]=js('!$("open-session").disabled')
  click("#open-session");wait('$("notice").textContent==="操作完成：空白会话"')
  d=get(url+"/api/status")
  checks["valid_short_target_actually_switches"]=d["session_id"]=="public-doc" and d["registry_ok"] and d["state"] is None and ops()==469 and len(raw())<=65536
  short_bytes=len(raw());snap("03-short-target-switched.png","#session-controls")
  checks["both_generated_preview_hashes_preserved"]=json.loads((runs/a/"nucleus-real-run-public-input/input.json").read_text())["input_hash"]==astate["input_hash"] and json.loads((runs/b/"nucleus-real-run-public-input/input.json").read_text())["input_hash"]==bstate["input_hash"]
  os.killpg(launch.pid,signal.SIGTERM);launch.wait(timeout=10);launch=None
  def closed(port):
   for _ in range(30):
    with socket.socket() as t:
     if t.connect_ex(("127.0.0.1",port))!=0:return True
    time.sleep(.1)
   return False
  checks["documented_launcher_test_port_closed"]=closed(launch_port)
  # Independent true exact byte limit: 3 sessions, all opens between the
  # two longest labels, 490 operations then two racing legitimate requests.
  eroot=root/"exact-runs";srv=s.ManagedServer(0,eroot);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();url=f"http://127.0.0.1:{srv.server_port}"
  d=step("new-session");ea=d["session_id"];d=step("new-session");eb=d["session_id"]
  while ops(eroot)<490:
   d=step("open-session",{"target":ea if d["session_id"]==eb else eb})
  preexact=len(raw(eroot));target=ea if d["session_id"]==eb else eb
  checks["real_exact_boundary_precondition"]=preexact==65403 and d["registry_ok"] and target in d["capacity"]["open_available"]
  with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
   futures=[pool.submit(post,url,"open-session",d,{"target":target}) for _ in range(2)]
   codes=[f.result()[0] for f in futures]
  exact=get(url+"/api/status");exbytes=raw(eroot);entries=sorted(p.name for p in eroot.iterdir())
  checks["concurrent_boundary_one_commits_one_rejected"]=sorted(codes) in ([200,403],[200,409]) and ops(eroot)==491
  checks["exact_65536_legal_and_readable"]=len(exbytes)==65536 and exact["registry_ok"] and exact["capacity"]["bytes_used"]==65536 and exact["session_id"]==target
  checks["new_at_exact_size_flagged_byte_capacity"]=exact["capacity"]["sessions_used"]==3 and exact["capacity"]["operations_used"]==491 and exact["capacity"]["new_block_reason"]=="byte_limit" and exact["capacity"]["open_available"]==[]
  code,v=post(url,"new-session",exact,{})
  checks["oversize_new_uses_no_directory_side_effect"]=code==400 and v["capacity_error"]=="byte_limit" and sorted(p.name for p in eroot.iterdir())==entries and raw(eroot)==exbytes
  code,v=post(url,"open-session",exact,{"target":ea if target==eb else eb})
  checks["oversize_open_leaves_exact_bytes_and_registry"]=code==400 and v["capacity_error"]=="byte_limit" and raw(eroot)==exbytes and get(url+"/api/status")["registry_ok"]
  (out/"registry-exact-65536.json").write_bytes(exbytes)
  checks["zero_model_approval"]=not any(p in ("/api/advance","/api/approve") for p in requests) and not list(root.rglob("started.json")) and not list(root.rglob("model-result.json")) and not list(root.rglob("approved.json"))
  (out/"metrics.json").write_text(json.dumps({"old_failure_pre_bytes":len(before),"old_failure_pre_operations":468,"short_target_bytes":short_bytes,"exact_limit_pre_bytes":preexact,"exact_limit_bytes":len(exbytes),"exact_limit_operations":ops(eroot),"race_HTTP_codes":codes},indent=2)+"\n")
 finally:
  s.Handler.do_POST=original_post;s.Handler.write=original_write;s.Handler.do_GET=original_get;s.doc.prepare=original_prepare
  if launch and launch.poll() is None:os.killpg(launch.pid,signal.SIGTERM);launch.wait(timeout=10)
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
