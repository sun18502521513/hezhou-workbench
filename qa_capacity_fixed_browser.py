# coding: utf-8
"""Actual isolated Chrome and HTTP tests for local input guidance.
No user data, provider login, native call or approval; temporary registry only."""
import argparse,base64,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,urllib.error,uuid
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
checks={};srv=th=None;c=ws=None;requests=[];original_post=s.Handler.do_POST;original_write=s.Handler.write;original_prepare=s.doc.prepare;original_get=s.Handler.do_GET;responses=[];get_requests=[]
def track(handler):
 requests.append(handler.path);return original_post(handler)
def track_get(handler):
 get_requests.append(handler.path);return original_get(handler)
def track_write(handler,code,body,content='application/json'):
 if handler.command=='POST':responses.append((handler.path,code))
 return original_write(handler,code,body,content)
def no_native(*args,**kw):raise AssertionError('model invocation forbidden in this test')
out=P/'qa-capacity-fixed-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-capacity-fixed-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs'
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
  def reg():return (runs/"doc-sessions.json").read_bytes()
  def ops():return len(json.loads(reg())["operations"])
  def change(target):js('$("session-list").value='+json.dumps(target)+'; $("session-list").dispatchEvent(new Event("change",{bubbles:true}))')
  def snap(name,sel):
   js('document.querySelector('+json.dumps(sel)+').scrollIntoView({block:"center"})');shot(name)
  astate=step("create",{"source_url":SOURCE,"text":"Public Python Path documentation describes read text returning decoded file contents."})
  a=astate["session_id"];astate=astate["state"]
  for _ in range(62):step("new-session")
  d=get(url+"/api/status")
  checks["real_63_capacity_counts_available"]=d["capacity"]["sessions_used"]==63 and d["capacity"]["sessions_max"]==64 and d["capacity"]["operations_used"]==62 and d["capacity"]["new_available"]
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready()
  checks["at_63_UI_visible_counts_and_new_available"]=js('$("session-capacity").textContent.includes("63 / 64") && !$("new-session-check").disabled')
  click("#new-session-check");click("#new-session");wait('$("notice").textContent==="操作完成：空白会话"')
  d=step("create",{"source_url":SOURCE,"text":"Public Python Path documentation explains that path objects represent filesystem paths, not file contents."})
  b=d["session_id"];bstate=d["state"]
  click("#refresh");ready()
  checks["real_64th_UI_created"]=d["capacity"]["sessions_used"]==64 and ops()==63
  checks["at_64_UI_capacity_clear_new_disabled"]=js('$("session-capacity").textContent.includes("64 / 64")&&$("session-capacity").textContent.includes("会话已满")&&$("new-session-check").disabled&&$("new-session").disabled&&!$("session-list").disabled')
  snap("01-fixed64-capacity.png","#session-controls")
  before=reg();n=len(requests);js('$("new-session-check").click();$("new-session").click()');time.sleep(.1)
  checks["at_64_disabled_new_no_HTTP"]=len(requests)==n and reg()==before
  d=get(url+"/api/status");code,v=post(url,"new-session",d,{})
  checks["at_64_direct_http_typed_session_rejection"]=code==400 and v["capacity_error"]=="session_limit" and reg()==before and get(url+"/api/status")["state"]==bstate
  change(a);checks["at_64_legal_open_enabled"]=js('!$("open-session").disabled')
  click("#open-session");wait('$("notice").textContent==="操作完成：preview"');checks["at_64_actual_existing_preview_restored"]=get(url+"/api/status")["state"]==astate
  d=get(url+"/api/status")
  while ops()<511:
   target=b if d["session_id"]==a else a;d=step("open-session",{"target":target})
  click("#refresh");ready()
  checks["at_511_UI_budget_and_legal_open"]=js('$("session-capacity").textContent.includes("511 / 512")')
  target=b if d["session_id"]==a else a;change(target);click("#open-session");wait('$("notice").textContent==="操作完成：preview"')
  d=get(url+"/api/status");before=reg();current_state=d["state"]
  checks["actual_512th_success_and_current_exact"]=ops()==512 and d["capacity"]["operations_used"]==512 and d["capacity"]["open_available"]==[] and d["state"]==(astate if target==a else bstate) and len(before)<=65536
  checks["at_512_UI_capacity_disables_management_only"]=js('$("session-capacity").textContent.includes("512 / 512")&&$("new-session-check").disabled&&$("open-session").disabled&&!$("refresh").disabled&&$("session-capacity").textContent.includes("当前任务仍可查看")')
  other=b if target==a else a;change(other);checks["at_512_target_disabled"]=js('$("open-session").disabled')
  snap("02-fixed512-capacity.png","#session-controls")
  # Simulate a stale/tampered button to exercise real typed HTTP rejection.
  npost=len(requests);nget=len(get_requests);js('$("open-session").disabled=false');click("#open-session")
  wait('$("notice").textContent.includes("已重新核实当前状态")')
  checks["typed_UI_rejection_one_POST_one_GET_no_retry"]=len(requests)==npost+1 and requests[-1]=="/api/open-session" and responses[-1]==("/api/open-session",400) and len(get_requests)==nget+1
  checks["typed_UI_rejection_preserves_verified_current"]=js('$("verified").textContent!=="未知" && $("workspace").textContent!=="状态未知" && $("open-session").disabled && $("notice").textContent.includes("管理操作上限")') and reg()==before and get(url+"/api/status")["state"]==current_state
  snap("03-fixed512-rejection-recovered.png","#notice")
  for action,extra in [("new-session",{}),("open-session",{"target":other})]:
   d=get(url+"/api/status");code,v=post(url,action,d,extra)
   checks["at_512_direct_"+action+"_typed"]=code==400 and v["capacity_error"]=="operation_limit" and reg()==before and get(url+"/api/status")["state"]==current_state
  # Wrong token is still rejected by the original same-origin/auth gate.
  d=get(url+"/api/status");bad=dict(d,token="0"*64);code,_=post(url,"open-session",bad,{"target":other})
  checks["wrong_token_still_403"]=code==403 and reg()==before
  # Exact restart of verified current state at budget boundary.
  srv.shutdown();srv.server_close();th.join(3);srv=s.ManagedServer(0,runs);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{srv.server_port}'
  restarted=get(url+"/api/status")
  checks["restart_retains_current_and_capacity"]=restarted["registry_ok"] and restarted["session_id"]==target and restarted["state"]==current_state and restarted["capacity"]["operations_used"]==512 and reg()==before
  checks["both_preview_records_unchanged"]=json.loads((runs/a/"nucleus-real-run-public-input/input.json").read_text())["input_hash"]==astate["input_hash"] and json.loads((runs/b/"nucleus-real-run-public-input/input.json").read_text())["input_hash"]==bstate["input_hash"]
  checks["zero_model_approval"]=not any(p in ("/api/advance","/api/approve") for p in requests) and not list(runs.rglob("started.json")) and not list(runs.rglob("model-result.json")) and not list(runs.rglob("approved.json"))
  (out/"metrics.json").write_text(json.dumps({"sessions":64,"operations":512,"registry_bytes":len(before),"real_POSTs":len(requests)},indent=2)+"\n")
 finally:
  s.Handler.do_POST=original_post;s.Handler.write=original_write;s.Handler.do_GET=original_get;s.doc.prepare=original_prepare
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
