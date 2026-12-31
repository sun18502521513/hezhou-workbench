# coding: utf-8
"""Actual managed GUI public-doc flow and report downloaded bytes; exactly one explicit native request, no retries."""
import argparse,base64,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,urllib.error,uuid,shutil
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--run-one-native',action='store_true',required=True);parser.parse_args()
SOURCE='https://docs.python.org/3.12/library/json.html'
TEXT='The Python json module serializes objects to JSON text and decodes JSON text back into Python objects.'
qa=P/('qa-managed-report-'+uuid.uuid4().hex);qa.mkdir(mode=0o700)
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
def start(root):
 srv=s.ManagedServer(0,root);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
 return srv,th,f'http://127.0.0.1:{srv.server_port}'
def stop(srv,th):
 srv.shutdown();srv.server_close();th.join(3)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=100).read())
def request(url,path,headers=None,data=None):
 req=urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),headers=headers or {},method='GET' if data is None else 'POST')
 try:
  with opener.open(req,timeout=100) as r:return r.status,r.read(),dict(r.headers)
 except urllib.error.HTTPError as e:return e.code,e.read(),dict(e.headers)
def headers(d,sha=None):return {'X-Workspace-Token':d['token'],'X-Session-ID':d['session_id'],'X-Revision':d['revision'],'X-Report-SHA256':sha or (d.get('state') or {}).get('proof',{}).get('sha256','0'*64)}
checks={};srv=th=None;c=ws=None;dispatched=False
with tempfile.TemporaryDirectory(prefix='hezhou-managed-report-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs';dbg=free();download=root/'download';download.mkdir()
 try:
  srv,th,url=start(runs)
  c=subprocess.Popen(['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-features=Translate,OptimizationHints','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost','--remote-debugging-address=127.0.0.1',f'--remote-debugging-port={dbg}','--remote-allow-origins=*',f'--user-data-dir={root}/chrome','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(100):
   try:tabs=get(f'http://127.0.0.1:{dbg}/json');break
   except Exception:time.sleep(.1)
  else:raise RuntimeError('isolated Chrome unavailable')
  ws=websocket.create_connection(tabs[0]['webSocketDebuggerUrl'],timeout=120,suppress_origin=True);seq=0
  def cmd(method,params={}):
   global seq
   seq+=1;i=seq;ws.send(json.dumps({'id':i,'method':method,'params':params}))
   while True:
    x=json.loads(ws.recv())
    if x.get('id')==i:
     if 'error' in x:raise RuntimeError(x)
     return x.get('result',{})
  def js(x):return cmd('Runtime.evaluate',{'expression':x,'returnByValue':True})['result'].get('value')
  def wait(x,seconds=20):
   end=time.monotonic()+seconds
   while time.monotonic()<end:
    if js(x):return
    time.sleep(.12)
   raise RuntimeError('UI wait failed: '+x+' '+str(js('document.body?.innerText'))[:600])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def type_text(sel,value):click(sel);cmd('Input.insertText',{'text':value})
  def select(value):
   cmd('Runtime.evaluate',{'expression':f'(()=>{{let q=document.getElementById("session-list");q.value={json.dumps(value)};q.dispatchEvent(new Event("change",{{bubbles:true}}))}})()'})
   wait('document.getElementById("session-list").value==='+json.dumps(value))
  def shot(name):(qa/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  def size(x,y):cmd('Emulation.setDeviceMetricsOverride',{'width':x,'height':y,'deviceScaleFactor':1,'mobile':False})
  def ready():wait('document.getElementById("notice").textContent==="状态已读取。"')
  def download_dir(path):
   try:cmd('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(path)})
   except RuntimeError:cmd('Page.setDownloadBehavior',{'behavior':'allow','downloadPath':str(path)})
  def wait_download(path):
   end=time.monotonic()+15
   while time.monotonic()<end:
    files=list(path.glob('*.txt'))
    if len(files)==1 and not list(path.glob('*.crdownload')):return files[0]
    time.sleep(.15)
   raise RuntimeError('browser did not download actual file')
  cmd('Page.enable');download_dir(download);size(1440,1200);cmd('Page.navigate',{'url':url});ready()
  initial=get(url+'/api/status')
  checks['empty_no_download']=js('document.getElementById("download-report").disabled') and request(url,'/api/report-download',headers(initial))[0]==409
  click('#new-session-check');click('#new-session');wait('document.getElementById("current-session").textContent.startsWith("doc-user-")')
  new=get(url+'/api/status');label=new['session_id'];workspace=runs/label/'nucleus-real-run-public-input'
  checks['actual_managed_new_empty']=new['state'] is None and new['token']!=initial['token']
  type_text('#source',SOURCE);type_text('#text',TEXT);click('#create');wait('!document.getElementById("send-check").disabled')
  preview=get(url+'/api/status')
  checks['actual_public_input_exact']=preview['state']['text']==TEXT and preview['state']['source_url']==SOURCE
  checks['preview_no_download']=js('document.getElementById("download-report").disabled') and request(url,'/api/report-download',headers(preview))[0]==409
  checks['preview_no_model_intent']=not (runs/label/'started.json').exists() and not list(download.iterdir())
  h=headers(preview);h.update({'Content-Type':'application/json','Origin':url})
  for name,ih,consent in [('wrong_sha','0'*64,s.doc.CONSENT),('missing_consent',preview['state']['input_hash'],'')]:
   code,_,_=request(url,'/api/advance',h,{'revision':preview['revision'],'event_id':uuid.uuid4().hex,'input_hash':ih,'consent':consent})
   checks[name+'_no_model']=code==400 and not (runs/label/'started.json').exists()
  shot('01-preview-no-download.png')
  assert all(checks.values()),checks
  # Exactly one actual model request, only after real UI consent.
  click('#send-check');click('#advance');dispatched=True
  wait('!!document.querySelector("#approval-check") || document.getElementById("notice").textContent.includes("拒绝")',seconds=110)
  pending=get(url+'/api/status')
  if pending['state']['phase']!='awaiting_approval':shot('02-model-not-confirmed.png');raise RuntimeError('native response or approval gate failed; no retry')
  m=pending['state']['model']
  checks['actual_native_model_single_receipt']=m['model_mode']=='native_subscription_cli' and m['observed_tool_events']==0 and pending['state']['model_receipt']['confirmed_calls']==1
  checks['actual_json_semantic_classification']=m['advice']['topic']=='serialization' and m['advice']['assessment']=='documented_behavior' and m['advice']['input_hash']==preview['state']['input_hash']
  checks['consent_timestamp_recorded']=pending['state']['consent_receipt']['verified'] and pending['state']['consent_receipt']['time_basis']=='api_acceptance'
  checks['awaiting_approval_download_denied']=js('document.getElementById("download-report").disabled') and request(url,'/api/report-download',headers(pending))[0]==409
  shot('02-awaiting-approval.png')
  assert all(checks.values()),checks
  click('#approval-check');click('.approval button');wait('document.getElementById("verified").textContent==="PASS"',seconds=100)
  complete=get(url+'/api/status');proof=complete['state']['proof']
  actual=workspace/'.agent-core/p-public-document/evidence.txt';raw=actual.read_bytes()
  checks['actual_approved_PASS_and_SHA']=complete['state']['phase']=='PASS' and proof['sha256']==hashlib.sha256(raw).hexdigest() and len(raw)==proof['bytes']
  checks['actual_approval_time_recorded']=complete['state']['approval_receipt']['status']=='verified' and complete['state']['approval_receipt']['time_basis']=='api_acceptance'
  checks['download_explicit_not_automatic']=not list(download.iterdir()) and js('!document.getElementById("download-report").disabled')
  h=headers(complete)
  checks['missing_token_denied']=request(url,'/api/report-download')[0]==403
  checks['wrong_report_sha_denied']=request(url,'/api/report-download',headers(complete,'0'*64))[0]==409
  checks['wrong_revision_denied']=request(url,'/api/report-download',dict(h,**{'X-Revision':'0'*64}))[0]==409
  checks['arbitrary_file_path_denied']=request(url,'/api/report-download?path=../../anything',h)[0]==404
  click('#download-report');wait('document.getElementById("download-status").textContent.includes("校验通过")')
  f=wait_download(download);checks['actual_browser_download_matches_SHA']=f.read_bytes()==raw and hashlib.sha256(f.read_bytes()).hexdigest()==proof['sha256']
  shutil.copy2(f,qa/'actual-downloaded-report.txt')
  shot('03-report-download-PASS.png')
  mp=workspace/'model-result.json';mf=(hashlib.sha256(mp.read_bytes()).hexdigest(),mp.stat().st_mtime_ns)
  # Tamper only the isolated QA artifact, restore exact bytes immediately.
  try:
   actual.write_bytes(raw+b'X');checks['tampered_report_download_denied']=request(url,'/api/report-download',h)[0]==409
   click('#refresh');wait('document.getElementById("download-report").disabled')
   checks['tampered_report_UI_disabled']=get(url+'/api/status')['state']['phase']=='failed'
  finally:actual.write_bytes(raw)
  click('#refresh');wait('document.getElementById("verified").textContent==="PASS"')
  checks['restored_report_PASS']=get(url+'/api/status')['state']['proof']==proof
  # Switch to another new empty session: stale token and wrong session must not retrieve the previous report.
  previous=get(url+'/api/status');click('#new-session-check');click('#new-session');wait('document.getElementById("current-session").textContent!=='+json.dumps(label))
  fresh=get(url+'/api/status')
  checks['old_token_after_switch_denied']=request(url,'/api/report-download',headers(previous))[0]==403
  checks['wrong_session_after_switch_denied']=request(url,'/api/report-download',dict(headers(fresh),**{'X-Session-ID':label}))[0]==409
  checks['empty_other_session_no_report']=request(url,'/api/report-download',headers(fresh,proof['sha256']))[0]==409
  select(label);click('#open-session');wait('document.getElementById("current-session").textContent==='+json.dumps(label))
  selected=get(url+'/api/status');checks['reopened_actual_report_SAME']=selected['state']['proof']==proof
  stop(srv,th);srv=th=None;srv,th,url=start(runs);restarted=get(url+'/api/status');cmd('Page.navigate',{'url':url});ready()
  checks['restart_retains_actual_PASS_and_proof']=restarted['session_id']==label and restarted['state']['proof']==proof and restarted['token']!=selected['token']
  download2=root/'second-download';download2.mkdir();download_dir(download2);click('#download-report');wait('document.getElementById("download-status").textContent.includes("校验通过")')
  f2=wait_download(download2);checks['restart_browser_download_exact_same']=f2.read_bytes()==raw
  for x in (360,390):
   size(x,844);cmd('Runtime.evaluate',{'expression':'scrollTo(0,0)'});checks[f'no_overflow_{x}']=js('document.documentElement.scrollWidth<=innerWidth');shot(f'04-mobile-{x}.png')
  checks['one_native_model_file_and_event_unchanged']=mf==(hashlib.sha256(mp.read_bytes()).hexdigest(),mp.stat().st_mtime_ns) and len(list(runs.rglob('model-result.json')))==1 and len([x for x in (runs/label/'events').glob('*.json') if json.loads(x.read_text())['action']=='/api/advance'])==1
  for name in ('input.json','model-result.json','pending.json','final.json'):shutil.copy2(workspace/name,qa/name)
  (qa/'sanitized-result.json').write_text(json.dumps(checks,indent=2))
 finally:
  (qa/'checks-partial.json').write_text(json.dumps(checks,indent=2))
  print('QA evidence:',qa,'native_dispatched_once:',dispatched,flush=True)
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:stop(srv,th)
print(json.dumps(checks,indent=2));assert all(checks.values())
