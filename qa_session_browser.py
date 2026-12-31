# coding: utf-8
"""Real browser session controls on isolated local registry. Never invokes a model."""
import base64,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,uuid
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent;qa=P/('qa-session-browser-'+uuid.uuid4().hex);qa.mkdir(mode=0o700,exist_ok=False)
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
TEXT='The documented Path read_text method returns a decoded string representing the contents of the target file.'
TEXT2='The Path read_text method returns text and closes the file after reading its contents.'
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
def start(root):
 srv=s.ManagedServer(0,root);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
 return srv,th,f'http://127.0.0.1:{srv.server_port}'
def stop(srv,th):
 srv.shutdown();srv.server_close();th.join(3)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=10).read())
checks={};srv=th=None;c=ws=None
with tempfile.TemporaryDirectory(prefix='hezhou-session-browser-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs';dbg=free()
 try:
  srv,th,url=start(runs)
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
   raise RuntimeError('UI wait failed: '+x+' '+str(js('document.body?.innerText'))[:600])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def type_text(sel,value):click(sel);cmd('Input.insertText',{'text':value})
  def key(k):
   for t in ('keyDown','keyUp'):cmd('Input.dispatchKeyEvent',{'type':t,'key':k,'code':k})
  def select(value):
   # Set the browser's real HTML select and emit its change event; the submit button is clicked.
   cmd('Runtime.evaluate',{'expression':f'(()=>{{let q=document.getElementById("session-list");q.value={json.dumps(value)};q.dispatchEvent(new Event("change",{{bubbles:true}}))}})()'})
   wait('document.getElementById("session-list").value==='+json.dumps(value))
  def shot(name):(qa/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  def size(x,y):cmd('Emulation.setDeviceMetricsOverride',{'width':x,'height':y,'deviceScaleFactor':1,'mobile':False})
  def ready():wait('document.getElementById("notice").textContent==="状态已读取。"')
  def fill(text):
   type_text('#source',SOURCE);type_text('#text',text);click('#create');wait('!document.getElementById("send-check").disabled')
  cmd('Page.enable');size(1440,1200);cmd('Page.navigate',{'url':url});ready()
  first=get(url+'/api/status')
  checks['managed_GUI_initial_empty']=first['managed'] and first['state'] is None and js('!document.getElementById("session-controls").hidden')
  checks['new_needs_explicit_confirmation']=js('document.getElementById("new-session").disabled && !document.getElementById("new-session-check").checked')
  fill(TEXT);old=get(url+'/api/status');old_label=old['session_id'];file=runs/old_label/'nucleus-real-run-public-input/input.json';before=(file.read_bytes(),file.stat().st_mtime_ns)
  checks['old_real_preview_created']=old['state']['phase']=='preview' and old['state']['text']==TEXT
  click('#send-check');checks['unfinished_consent_checkbox_selected']=js('document.getElementById("send-check").checked')
  click('#new-session-check');click('#new-session');wait('document.getElementById("current-session").textContent.startsWith("doc-user-")')
  new=get(url+'/api/status');label=new['session_id']
  checks['new_actual_UI_session_empty']=new['state'] is None and label!=old_label and len(new['sessions'])==2
  checks['new_no_old_draft_or_consent']=js('document.getElementById("source").value==="" && document.getElementById("text").value==="" && !document.getElementById("send-check").checked && document.getElementById("advance").disabled')
  checks['new_token_rotated']=new['token']!=old['token']
  shot('02-new-empty-session.png')
  fill(TEXT2);second=get(url+'/api/status')
  checks['second_independent_preview']=second['state']['text']==TEXT2 and second['state']['input_hash']!=old['state']['input_hash']
  select(old_label);click('#open-session');wait('document.getElementById("current-session").textContent==="public-doc"')
  restored=get(url+'/api/status');checks['old_preview_reopened_exact']=restored['state']==old['state']
  checks['old_unsent_consent_not_restored']=js('!document.getElementById("send-check").checked && document.getElementById("advance").disabled')
  checks['old_local_content_bytes_mtime_preserved']=before==(file.read_bytes(),file.stat().st_mtime_ns)
  shot('03-first-session-restored.png')
  select(label);click('#open-session');wait('document.getElementById("current-session").textContent==='+json.dumps(label))
  shown=get(url+'/api/status');checks['second_reopened_exact']=shown['state']==second['state']
  stop(srv,th);srv=th=None;srv,th,url=start(runs);after=get(url+'/api/status')
  cmd('Page.navigate',{'url':url});ready()
  checks['restart_restores_current_and_all_sessions']=after['session_id']==label and after['state']==second['state'] and set(after['sessions'])=={old_label,label}
  checks['restart_rotates_token']=after['token']!=shown['token']
  checks['old_original_preserved_after_restart']=before==(file.read_bytes(),file.stat().st_mtime_ns)
  for x in (360,390):
   size(x,844);cmd('Runtime.evaluate',{'expression':'scrollTo(0,0)'});checks[f'no_overflow_{x}']=js('document.documentElement.scrollWidth<=innerWidth');shot(f'04-mobile-{x}.png')
  checks['no_model_or_approval_dispatch_any_session']=not list(runs.rglob('started.json')) and not list(runs.rglob('model-result.json')) and not list(runs.rglob('approved.json'))
  (qa/'sanitized-result.json').write_text(json.dumps(checks,indent=2))
 finally:
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:stop(srv,th)
print(json.dumps(checks,indent=2));assert all(checks.values())
