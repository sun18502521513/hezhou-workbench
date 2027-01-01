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
checks={};srv=th=None;c=ws=None;requests=[];original_post=s.Handler.do_POST;original_write=s.Handler.write;original_prepare=s.doc.prepare;original_get=s.Handler.do_GET;original_runner=s.doc.n.run_bounded;original_cli=s.doc.n.CLI;provider_calls=[];fixture_hash=None;responses=[];get_requests=[]
def track(handler):
 requests.append(handler.path);return original_post(handler)
def track_get(handler):
 get_requests.append(handler.path);return original_get(handler)
def track_write(handler,code,body,content='application/json'):
 if handler.command=='POST':responses.append((handler.path,code))
 return original_write(handler,code,body,content)
def synthetic_runner(argv,work,timeout):
 # Deliberately process-local fixture: production parser and receipt contract
 # run as usual, but no executable/network/model is invoked. UI receipt here
 # is synthetic test evidence, never a real model call.
 assert argv[0]=="/usr/bin/false" and fixture_hash and not list(work.iterdir())
 provider_calls.append("synthetic")
 advice={"input_hash":fixture_hash,"topic":"serialization","assessment":"documented_behavior","caveats":["verify_runtime_version"],"action_authorized":False}
 rows=[{"type":"thread.started","thread_id":"synthetic-capacity-fixture"},{"type":"turn.started"},{"type":"item.completed","item":{"id":"fixture","type":"agent_message","text":json.dumps(advice)}},{"type":"turn.completed","usage":{"input_tokens":1,"cached_input_tokens":0,"cache_write_input_tokens":0,"output_tokens":1,"reasoning_output_tokens":0}}]
 return ("\n".join(json.dumps(x) for x in rows)+"\n").encode(),b"",0
out=P/'qa-capacity-synthetic-report-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-capacity-synthetic-report-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs'
 try:
  s.Handler.do_POST=track;s.Handler.write=track_write;s.Handler.do_GET=track_get;s.doc.n.CLI='/usr/bin/false';s.doc.n.run_bounded=synthetic_runner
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
  def step(action,d,extra={}):
   code,state=post(url,action,d,extra)
   if code!=200:raise RuntimeError(f"unexpected HTTP {code} at {action}")
   return state
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready()
  click("#example");click("#create");wait('$("notice").textContent==="操作完成：preview"')
  preview=get(url+"/api/status");fixture_hash=preview["state"]["input_hash"]
  checks["synthetic_provider_not_called_before_consent"]=provider_calls==[] and js('$("advance").disabled')
  click("#send-check");click("#advance");wait('$("notice").textContent==="操作完成：awaiting_approval"')
  awaiting=get(url+"/api/status")
  checks["synthetic_transport_parsed_once_no_real_model"]=provider_calls==["synthetic"] and awaiting["state"]["phase"]=="awaiting_approval" and awaiting["state"]["model"]["observed_tool_events"]==0 and bool(awaiting["state"]["hash"])
  checks["real_core_approval_gate_waits"]=awaiting["state"]["core_status"]=="awaiting_approval" and js('document.querySelector(".approval button").disabled')
  click("#approval-check");click(".approval button");wait('$("notice").textContent==="操作完成：PASS"')
  d=get(url+"/api/status");expected=d["state"]["proof"]["sha256"]
  checks["synthetic_provider_real_core_explicit_approval_PASS"]=d["state"]["phase"]=="PASS" and d["state"]["proof"]["bytes"]>0 and d["state"]["approval_receipt"]["status"]=="verified" and provider_calls==["synthetic"]
  public=d["session_id"];work=runs/public/"nucleus-real-run-public-input";artifact=work/".agent-core/p-public-document/evidence.txt"
  checks["real_local_report_hash_matches"]=hashlib.sha256(artifact.read_bytes()).hexdigest()==expected
  original=(artifact.read_bytes(),artifact.stat().st_mtime_ns)
  d=step("new-session",d);a=d["session_id"];d=step("new-session",d);b=d["session_id"]
  # 92 short-target cycles keep genuine serialized size within existing bound;
  # no fake registry writes and no model replays during switching.
  for _ in range(92):
   d=step("open-session",d,{"target":public});d=step("open-session",d,{"target":a})
  while d["capacity"]["operations_used"]<511:
   d=step("open-session",d,{"target":b if d["session_id"]==a else a})
  d=step("open-session",d,{"target":public})
  checks["actual_512_full_capacity_current_PASS"]=d["capacity"]["operations_used"]==512 and d["session_id"]==public and d["state"]["phase"]=="PASS" and d["state"]["proof"]["sha256"]==expected
  click("#refresh");ready()
  checks["PASS_UI_download_enabled_while_management_disabled"]=js('$("verified").textContent==="PASS" && !$("download-report").disabled && $("new-session-check").disabled && !$("refresh").disabled')
  download=root/"downloads";download.mkdir()
  try:cmd("Browser.setDownloadBehavior",{"behavior":"allow","downloadPath":str(download)})
  except RuntimeError:cmd("Page.setDownloadBehavior",{"behavior":"allow","downloadPath":str(download)})
  click("#download-report");wait('$("download-status").textContent.includes("SHA-256 校验通过")')
  for _ in range(100):
   files=list(download.glob("*.txt"))
   if len(files)==1:break
   time.sleep(.1)
  else:raise RuntimeError("no download")
  checks["real_download_hash_matches_actual_local_core"]=hashlib.sha256(files[0].read_bytes()).hexdigest()==expected
  checks["no_report_mutation_or_model_replay"]=original==(artifact.read_bytes(),artifact.stat().st_mtime_ns) and provider_calls==["synthetic"] and requests.count("/api/advance")==1 and requests.count("/api/approve")==1
  shot("01-synthetic-provider-real-PASS-download.png")
  (out/"metrics.json").write_text(json.dumps({"synthetic_provider_callbacks":len(provider_calls),"real_model_calls":0,"real_local_core_approval":1,"management_operations":512,"verified_report_bytes":len(original[0]),"report_sha256":expected},indent=2)+"\n")
 finally:
  s.Handler.do_POST=original_post;s.Handler.write=original_write;s.Handler.do_GET=original_get;s.doc.prepare=original_prepare;s.doc.n.CLI=original_cli;s.doc.n.run_bounded=original_runner
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
