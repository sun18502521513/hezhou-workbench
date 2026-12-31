# coding: utf-8
"""Actual isolated Chrome and HTTP tests for delayed POST receipts.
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
checks={};srv=th=None;c=ws=None;requests=[];status_gets=[];original_post=s.Handler.do_POST;original_get=s.Handler.do_GET
def track_get(handler):
 if handler.path=="/api/status":status_gets.append(1)
 return original_get(handler)
hold={'path':None,'entered':threading.Event(),'release':threading.Event(),'done':threading.Event(),'response':None}
def track(handler):
 requests.append(handler.path)
 if handler.path!=hold['path'] or hold['entered'].is_set():return original_post(handler)
 reply=[];write=handler.write
 handler.write=lambda *args,**kwargs:reply.append((args,kwargs))
 try:original_post(handler)
 finally:handler.write=write
 assert len(reply)==1,reply
 hold['response']=reply[0][0][0];hold['entered'].set()
 if hold['release'].wait(40):
  try:write(*reply[0][0],**reply[0][1])
  except (BrokenPipeError,ConnectionResetError):pass
 hold['done'].set()
def arm(path):
 hold.update(path=path,entered=threading.Event(),release=threading.Event(),done=threading.Event(),response=None)
def release():
 hold['release'].set();assert hold['done'].wait(3)

out=P/'qa-action-timeout-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-action-timeout-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs'
 try:
  s.Handler.do_POST=track;s.Handler.do_GET=track_get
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
   end=time.monotonic()+20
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
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1200,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready();type_text('#source',SOURCE)
  fill(ASCII40)
  arm('/api/create');start=time.monotonic();click('#create');assert hold['entered'].wait(3)
  checks['backend_real_create_accepted_and_persisted']=hold['response']==200 and get(url+'/api/status')['state']['phase']=='preview' and len(list(runs.rglob('input.json')))==1 and len(list(runs.rglob('events/*.json')))==1
  checks['one_real_create_post']=requests==['/api/create']
  checks['inflight_actions_disabled']=js('$("refresh").disabled && $("create").disabled && $("advance").disabled && $("download-report").disabled')
  get_count=len(status_gets)
  if baseline:
   time.sleep(17)
   checks['old_still_busy_after_17s_with_refresh_disabled']=js('$("refresh").disabled && $("create").disabled && $("notice").textContent.includes("正在执行")')
   checks['no_automatic_resend']=requests==['/api/create']
   shot('01-baseline-stuck.png')
   release();wait('$("notice").textContent==="操作完成：preview"')
  else:
   wait('$("notice").textContent.includes("操作回执等待超时") && !$("refresh").disabled')
   checks['fast_action_timeout_observed']=14<=time.monotonic()-start<=18
   checks['unknown_not_claiming_failure_or_success']=js('$("verified").textContent==="未知" && $("notice").textContent.includes("可能仍在执行") && $("create").disabled && $("advance").disabled && $("download-report").disabled && $("new-session").disabled && $("open-session").disabled')
   checks['no_automatic_post_or_status_retry']=requests==['/api/create'] and len(status_gets)==get_count
   shot('02-timeout-recoverable.png')
   click('#refresh');ready()
   checks['manual_refresh_recovers_committed_preview_no_new_create']=requests==['/api/create'] and js('$("workspace").textContent!=="尚未创建" && $("create").disabled && !$("send-check").checked && $("advance").disabled') and len(list(runs.rglob('events/*.json')))==1
   shot('03-recovered-preview.png')
   # Explicitly switch to another session before delivering the old real response.
   click('#new-session-check');click('#new-session');wait('$("current-session").textContent.startsWith("doc-user-")')
   current=get(url+'/api/status')['session_id']
   release();time.sleep(.5)
   checks['late_create_receipt_cannot_undo_confirmed_session_switch']=js('$("current-session").textContent==='+json.dumps(current)+' && $("workspace").textContent==="尚未创建" && !$("create").disabled')
   arm('/api/new-session');t=time.monotonic();click('#new-session-check');click('#new-session');assert hold['entered'].wait(3)
   target=get(url+'/api/status')['session_id']
   checks['real_session_switch_committed_once']=hold['response']==200 and target!=current and len(get(url+'/api/status')['sessions'])==3
   wait('$("notice").textContent.includes("操作回执等待超时") && !$("refresh").disabled')
   checks['switch_timeout_unknown_without_auto_retry']=14<=time.monotonic()-t<=18 and requests==['/api/create','/api/new-session','/api/new-session'] and js('$("verified").textContent==="未知" && $("create").disabled && $("new-session").disabled')
   click('#refresh');ready()
   checks['manual_refresh_recovers_actual_session_once']=js('$("current-session").textContent==='+json.dumps(target)+' && !$("create").disabled') and len(get(url+'/api/status')['sessions'])==3
   release();time.sleep(.5)
   checks['late_switch_ack_does_not_replace_fresh_status']=js('$("notice").textContent==="状态已读取。" && $("current-session").textContent==='+json.dumps(target))
   checks['long_actions_keep_model_core_budget']=js('actionResponseTimeout("advance")===180000 && actionResponseTimeout("approve")===180000 && actionResponseTimeout("create")===15000 && actionResponseTimeout("open-session")===15000 && actionResponseTimeout("new-session")===15000')
  checks['no_model_approval_or_dispatch_records']=not list(runs.rglob('started.json')) and not list(runs.rglob('approved.json')) and not list(runs.rglob('model-result.json'))
 finally:
  hold['release'].set()
  s.Handler.do_POST=original_post;s.Handler.do_GET=original_get
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
