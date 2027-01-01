"""Isolated real Chrome read-only regression against an already-approved public sample.
No native model invocation; sends no advance or approve action."""
import argparse, hashlib,json, pathlib,socket,subprocess,tempfile,threading,time,urllib.request,shutil,sys,os,uuid
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent
arg=argparse.ArgumentParser()
arg.add_argument('receipt',type=pathlib.Path)
arg.add_argument('--baseline-assets',type=pathlib.Path,help='read-only previous release assets, for actual baseline reproduction')
a=arg.parse_args();a.baseline=a.baseline_assets is not None
if a.baseline:s.HERE=a.baseline_assets.resolve()
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
TEXT='The documented Path read_text method returns a decoded string representing the contents of the target file.'
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
def start(root,port,managed=False):
 srv=s.ManagedServer(port,root) if managed else s.Server(port,root);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
 return srv,th,f'http://127.0.0.1:{srv.server_port}'
def stop(srv,th):
 srv.shutdown();srv.server_close();
 if not srv.lock.closed:srv.lock.close()
 th.join(3)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=10).read())
def filehashes(root):
 return {str(x.relative_to(root)):hashlib.sha256(x.read_bytes()).hexdigest() for x in root.rglob('*') if x.is_file()}
checks={};srv=th=None;c=ws=None
original=filehashes(a.receipt)
with tempfile.TemporaryDirectory(prefix='hezhou-stale-ui-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs';runs.mkdir(mode=0o700)
 receipt=a.receipt.resolve()
 port=free();dbg=free()
 try:
  srv,th,url=start(receipt,port)
  live=get(url+'/api/status');assert live['state']['phase']=='PASS'
  known_sha=live['state']['proof']['sha256']
  checks['authentic_existing_pass']=live['state']['proof']['bytes']>0 and live['state']['model_receipt']['confirmed_calls']==1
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
    time.sleep(.12)
   raise RuntimeError('UI wait failed: '+x+' '+str(js('document.body?.innerText'))[:500])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def type_text(sel,value):click(sel);cmd('Input.insertText',{'text':value})
  def shot(name):
   import base64
   out=P/'qa-stale-ui-private'
   out.mkdir(mode=0o700,exist_ok=True)
   (out/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1200,'deviceScaleFactor':1,'mobile':False})
  cmd('Page.navigate',{'url':url});wait('document.getElementById("verified")?.textContent==="PASS"')
  checks['real_ui_initial_pass']=js('!document.getElementById("download-report").disabled')
  saved=filehashes(receipt)
  stop(srv,th);srv=th=None
  click('#refresh')
  wait('document.getElementById("notice").textContent!=="状态已读取。"')
  time.sleep(.5)
  state=js('({verified:$("verified").textContent,download:$("download-report").disabled,confirm:$("new-session-check").disabled,notice:$("notice").textContent,receipt:$("receipt").innerText,report:$("result").innerText,advance:$("advance").disabled,create:$("create").disabled,select:$("session-list").disabled})')
  if a.baseline:
   checks['reproduced_pass_stays_after_refresh_failed']=state['verified']=='PASS'
   checks['reproduced_download_enabled_after_failure']=not state['download']
   checks['reproduced_pass_receipt_stale']=not state['download']
   checks['receipt_still_claims_verified']=('本地审批与产物已验真' in state['receipt'])
   shot('01-before-stale.jpg.png')
  else:
   checks['failed_refresh_marks_status_unknown']=state['verified']=='未知' and '未能确认' in state['notice']
   checks['offline_report_and_receipt_not_current_pass']='PASS' not in state['report'] and '本地审批与产物已验真' not in state['receipt']
   checks['offline_all_transaction_controls_disabled']=all(state[x] for x in ('download','advance','create'))
   checks['offline_refresh_enabled']=js('!$("refresh").disabled')
   checks['offline_freshness_label_explicit_unknown']=js('$("status-freshness").textContent.includes("当前状态未知")')
   shot('02-candidate-offline.png')
   # User can explicitly refresh a restarted server; no model dispatch.
   srv,th,url=start(receipt,port)
   click('#refresh');wait('$("verified").textContent==="PASS" && !$("download-report").disabled')
   restored=get(url+'/api/status')
   checks['same_report_after_explicit_reconnect']=restored['state']['proof']['sha256']==known_sha and restored['token']!=live['token']
   checks['online_freshness_warns_not_realtime']=js('$("status-freshness").textContent.includes("非实时监测")')
   checks['unchanged_existing_receipt_bytes']=saved==filehashes(receipt)
   shot('03-candidate-reconnect.png')
   download=root/'download';download.mkdir()
   try:cmd('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(download)})
   except RuntimeError:cmd('Page.setDownloadBehavior',{'behavior':'allow','downloadPath':str(download)})
   click('#download-report')
   wait('$("download-status").textContent.includes("SHA-256 校验通过") && !$("download-report").disabled')
   end=time.monotonic()+10
   while time.monotonic()<end and (not list(download.glob('*.txt')) or list(download.glob('*.crdownload'))):time.sleep(.1)
   paths=list(download.glob('*.txt'))
   checks['existing_verified_browser_download_bytes_unchanged']=len(paths)==1 and hashlib.sha256(paths[0].read_bytes()).hexdigest()==known_sha and len(paths[0].read_bytes())==live['state']['proof']['bytes']
   # Download connection loss invalidates the prior PASS too.
   stop(srv,th);srv=th=None
   click('#download-report');wait('$("notice").textContent.includes("未能确认当前状态")')
   checks['failed_download_marks_unknown_and_no_retry']=js('$("verified").textContent==="未知" && $("download-report").disabled && !$("refresh").disabled')
   # Fresh isolated managed server; no auto draft save or model permission.
   srv,th,url=start(runs,port,managed=True)
   cmd('Page.navigate',{'url':url});wait('!$("session-controls").hidden && $("notice").textContent==="状态已读取。"')
   click('#new-session-check');click('#new-session');wait('$("current-session").textContent.startsWith("doc-user-")')
   fresh=get(url+'/api/status')
   checks['new_session_keeps_original_contract']=fresh['state'] is None
   type_text('#source',SOURCE);type_text('#text',TEXT)
   stop(srv,th);srv=th=None
   click('#refresh');wait('$("notice").textContent.includes("未能确认当前状态") && !$("refresh").disabled')
   checks['draft_retained_during_same_session_outage']=js('$("source").value==='+json.dumps(SOURCE)+' && $("text").value==='+json.dumps(TEXT))
   srv,th,url=start(runs,port,managed=True);click('#refresh');wait('$("notice").textContent==="状态已读取。" && !$("create").disabled')
   checks['draft_retained_after_same_session_recovery']=js('$("source").value==='+json.dumps(SOURCE)+' && $("text").value==='+json.dumps(TEXT))
   # A rejected create is not success, does not erase draft, and is not retried.
   js('$("text").value='+json.dumps(TEXT+" "+"A"*40))
   click('#create');wait('$("notice").textContent.includes("未能确认当前状态")')
   checks['rejected_create_fail_closed']=js('$("verified").textContent==="未知" && $("create").disabled && $("advance").disabled && !$("refresh").disabled')
   checks['rejected_create_no_write']=get(url+'/api/status')['state'] is None
   click('#refresh');wait('$("notice").textContent==="状态已读取。" && !$("create").disabled')
   checks['rejected_create_draft_retained']=js('$("text").value==='+json.dumps(TEXT+" "+"A"*40))
   js('$("text").value='+json.dumps(TEXT))
   click('#create');wait('!$("send-check").disabled')
   checks['recovered_preview_has_no_model_permission']=js('!$("send-check").checked && $("advance").disabled')
   checks['new_session_never_dispatches_model'] = not list((runs/fresh['session_id']).rglob('started.json'))
   # Block one actual status handler before it acquires the server guard.
   # The browser times out, then explicitly refreshes and switches before the old
   # response is released. No fake successful status, no model calls.
   original_get=s.Handler.do_GET;entered=threading.Event();release=threading.Event();finished=threading.Event();old_result=[]
   def delay_get(handler):
    if handler.path=='/api/status' and not entered.is_set():
     entered.set()
     # Snapshot genuinely generated by backend *at the old session*.
     old=handler.server.status()
     if release.wait(25):
      try:handler.write(200,old)
      finally:finished.set()
     return
    return original_get(handler)
   s.Handler.do_GET=delay_get
   try:
    click('#send-check');click('#refresh')
    assert entered.wait(3)
    checks['slow_response_disables_writes_and_refresh']=js('$("verified").textContent==="未知" && $("advance").disabled && !$("send-check").checked && $("create").disabled && $("new-session").disabled && $("open-session").disabled && $("download-report").disabled && $("refresh").disabled')
    shot('04-slow-unknown.png')
    wait('$("notice").textContent.includes("未能确认当前状态") && !$("refresh").disabled')
    checks['timeout_explicit_unknown']=js('$("verified").textContent==="未知" && $("advance").disabled && $("download-report").disabled')
    click('#refresh');wait('$("notice").textContent==="状态已读取。" && !$("send-check").disabled')
    checks['manual_reconnect_does_not_restore_consent']=js('!$("send-check").checked && $("advance").disabled')
    js('(()=>{$("session-list").value="public-doc";$("session-list").dispatchEvent(new Event("change"));})()')
    click('#open-session');wait('$("current-session").textContent==="public-doc" && !$("create").disabled')
    release.set();assert finished.wait(5);time.sleep(.3)
    checks['old_delayed_response_cannot_restore_other_session']=js('$("current-session").textContent==="public-doc" && $("workspace").textContent==="尚未创建" && $("advance").disabled && !$( "create").disabled')
   finally:
    release.set();s.Handler.do_GET=original_get
   checks['all_isolated_managed_sessions_no_native_or_approval']=not list(runs.rglob('started.json')) and not list(runs.rglob('approved.json')) and not list(runs.rglob('model-result.json'))
 finally:
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:stop(srv,th)
checks['original_receipt_unchanged']=original==filehashes(a.receipt)
(P/'qa-stale-ui-private'/('baseline-checks.json' if a.baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
