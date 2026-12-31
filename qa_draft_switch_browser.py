# coding: utf-8
"""Real browser tests for explicit discard of an unsent draft. No model or approval."""
import argparse,base64,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,uuid
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent;qa=P/'qa-draft-guard-private';qa.mkdir(mode=0o700,exist_ok=True)
a=argparse.ArgumentParser();a.add_argument('--baseline-assets',type=pathlib.Path);args=a.parse_args();baseline=args.baseline_assets is not None
if baseline:s.HERE=args.baseline_assets.resolve()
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
checks={};srv=th=None;c=ws=None;requests=[];original=s.Handler.do_POST
def track(handler):requests.append(handler.path);return original(handler)
with tempfile.TemporaryDirectory(prefix='hezhou-session-browser-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs';dbg=free()
 try:
  s.Handler.do_POST=track;srv,th,url=start(runs)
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
  fill(TEXT);old=get(url+'/api/status');old_file=runs/'public-doc/nucleus-real-run-public-input/input.json';saved=old_file.read_bytes()
  click('#new-session-check');click('#new-session');wait('$("current-session").textContent.startsWith("doc-user-")')
  fresh=get(url+'/api/status');sid=fresh['session_id']
  type_text('#source',SOURCE);type_text('#text',TEXT2);select('public-doc')
  checks['real_prior_preview_and_unsaved_current_draft']=old['state']['phase']=='preview' and fresh['state'] is None and js('$("text").value==='+json.dumps(TEXT2)) and not list((runs/sid).rglob('input.json'))
  if baseline:
   checks['old_switch_enabled_without_draft_discard_confirmation']=js('!$("open-session").disabled && !$("new-session-check").checked')
   shot('01-baseline-risk.png')
   click('#open-session');wait('$("current-session").textContent==="public-doc"')
   checks['old_actual_switch_clears_unsaved_text']=get(url+'/api/status')['session_id']=='public-doc' and js('$("text").value==='+json.dumps(TEXT))
   select(sid);click('#open-session');wait('$("current-session").textContent==='+json.dumps(sid))
   checks['old_draft_cannot_be_restored']=js('$("source").value==="" && $("text").value===""') and get(url+'/api/status')['state'] is None
   shot('02-baseline-draft-lost.png')
  else:
   checks['candidate_unsaved_draft_blocks_switch']=js('$("open-session").disabled && !$("draft-switch-confirm").hidden && getComputedStyle($("draft-switch-confirm")).display!=="none" && !$("draft-switch-check").checked')
   n=len(requests);click('#open-session');time.sleep(.2)
   checks['blocked_click_sends_no_http_and_keeps_text']=len(requests)==n and js('$("source").value==='+json.dumps(SOURCE)+' && $("text").value==='+json.dumps(TEXT2)) and get(url+'/api/status')['session_id']==sid
   shot('03-draft-protected.png')
   click('#draft-switch-check');checks['explicit_discard_enables_switch']=js('!$("open-session").disabled')
   # Editing after confirmation invalidates that one-use choice.
   type_text('#text',' More documented context.')
   checks['edit_invalidates_discard_permission']=js('$("open-session").disabled && !$("draft-switch-check").checked')
   click('#draft-switch-check');select(sid);select('public-doc')
   checks['selection_change_invalidates_discard_permission']=js('$("open-session").disabled && !$("draft-switch-check").checked')
   click('#draft-switch-check');click('#refresh');ready()
   checks['explicit_refresh_invalidates_discard_permission_and_keeps_draft']=js('$("open-session").disabled && !$("draft-switch-check").checked && $("text").value.includes("More documented context.")')
   n=len(requests);click('#draft-switch-check');click('#open-session');wait('$("current-session").textContent==="public-doc"')
   checks['explicit_discard_switch_once_original_preview_preserved']=len(requests)==n+1 and old_file.read_bytes()==saved and get(url+'/api/status')['state']==old['state'] and js('$("text").value==='+json.dumps(TEXT))
   checks['discard_permission_not_carried_to_other_session']=js('$("draft-switch-confirm").hidden && getComputedStyle($("draft-switch-confirm")).display==="none" && !$("draft-switch-check").checked')
   select(sid);checks['saved_preview_opens_without_unnecessary_prompt']=js('!$("open-session").disabled && $("draft-switch-confirm").hidden')
   click('#open-session');wait('$("current-session").textContent==='+json.dumps(sid))
   checks['explicit_discard_does_not_persist_draft']=js('$("source").value==="" && $("text").value===""') and not list((runs/sid).rglob('input.json'))
   # A source-only draft is also protected; clearing it restores uncomplicated selection.
   type_text('#source',SOURCE);select('public-doc')
   click('#new-session-check');checks['new_session_label_explicitly_discards_unsent_draft']=js('$("new-session-check").parentElement.innerText.includes("放弃未提交草稿") && !$("new-session").disabled')
   type_text('#text',TEXT2)
   checks['editing_clears_new_session_discard_permission']=js('!$("new-session-check").checked && $("new-session").disabled')
   js('$("text").value="";$("text").dispatchEvent(new Event("input",{bubbles:true}))')
   checks['source_only_draft_is_protected']=js('$("open-session").disabled && !$("draft-switch-confirm").hidden')
   js('$("source").value="";$("source").dispatchEvent(new Event("input",{bubbles:true}))')
   checks['empty_draft_restores_normal_switch']=js('!$("open-session").disabled && $("draft-switch-confirm").hidden')
   click('#open-session');wait('$("current-session").textContent==="public-doc"')
   checks['empty_switch_works']=get(url+'/api/status')['state']==old['state']
   for x in (360,390):
    size(x,844);checks[f'no_overflow_{x}']=js('document.documentElement.scrollWidth<=innerWidth')
  checks['prior_preview_bytes_unchanged']=old_file.read_bytes()==saved
  checks['no_native_or_approval']=not list(runs.rglob('started.json')) and not list(runs.rglob('model-result.json')) and not list(runs.rglob('approved.json'))
  (qa/('baseline.json' if baseline else 'candidate.json')).write_text(json.dumps(checks,indent=2)+'\n')
 finally:
  s.Handler.do_POST=original
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:stop(srv,th)
print(json.dumps(checks,indent=2));assert all(checks.values()),checks
