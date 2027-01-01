# coding: utf-8
import argparse,base64,hashlib,json,os,pathlib,socket,subprocess,sys,tempfile,threading,time,urllib.request,urllib.error,uuid
import websocket
P=pathlib.Path(__file__).resolve().parent
a=argparse.ArgumentParser()
a.add_argument('mode',choices=['old','new'],default='new',nargs='?')
a.add_argument('--source',type=pathlib.Path,help='frozen public source root (required for old baseline)')
a.add_argument('--out',type=pathlib.Path,default=P/'qa-rejection-recovery-private')
a=a.parse_args()
if a.mode=='old' and a.source is None:a.error('old mode requires a frozen baseline --source')
root=(a.source or P).resolve();sys.path.insert(0,str(root))
import public_input_server as s
SOURCE='https://docs.python.org/3.12/library/json.html'
GOOD='Python JSON documentation describes how to convert a dictionary or list into a JSON representation.'
BAD=[('code_brackets','The Python JSON example serializes a list such as [one, two] into a text representation.'),('code_quote','The Python JSON documentation uses a string such as "one" in a public example.'),('path_slash','The Python JSON documentation discusses JSON output and the input/output concepts.'),('synthetic_policy','The Python documentation examples can contain a string named password in fictional sample data.')]
check={};requests=[];wire=[];fault={'next':None,'post':None};srv=th=c=ws=None
orig_post=s.Handler.do_POST;orig_get=s.Handler.do_GET;orig_write=s.Handler.write
def track_post(handler):
 requests.append(handler.path);return orig_post(handler)
def track_write(handler,code,body,content='application/json'):
 # Intentional transport fault in isolated test only, after real durable create.
 if handler.path=='/api/create' and code==200 and fault['post']=='after_create':
  fault['post']=None;code=400;body={'error':'synthetic untyped after-write error'}
 if handler.path=='/api/create' and handler.command=='POST':wire.append({'status':code,'keys':sorted(body) if isinstance(body,dict) else [],'code':body.get('create_error') if isinstance(body,dict) else None})
 return orig_write(handler,code,body,content)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=5).read())
def post(url,action,old,extra):
 d={'revision':old['revision'],'event_id':uuid.uuid4().hex,**extra}
 headers={'Origin':url,'Content-Type':'application/json','X-Workspace-Token':old['token']}
 if old.get('managed'):headers['X-Session-ID']=old['session_id']
 req=urllib.request.Request(url+'/api/'+action,data=json.dumps(d,ensure_ascii=False).encode(),headers=headers,method='POST')
 try:
  with opener.open(req,timeout=5) as r:return r.status,json.loads(r.read())
 except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
def track_get(handler):
 if handler.path=='/api/status':
  requests.append('GET/status')
  action=fault['next'];fault['next']=None
  if action=='unavailable':return handler.write(503,{'error':'synthetic isolated status transport failure'})
  if action in ('switch','preview'):
   old=handler.server.status()
   code,_=post(url,'new-session' if action=='switch' else 'create',old,{} if action=='switch' else {'source_url':SOURCE,'text':GOOD})
   check['real_competing_'+action]=code==200
 return orig_get(handler)
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
def snap():
 with srv.guard:return srv.status()
out=a.out.resolve()/a.mode;out.mkdir(mode=0o700,parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-rejection-') as d:
 td=pathlib.Path(d).resolve();runs=td/'runs';home=td/'home';home.mkdir(mode=0o700)
 try:
  s.Handler.do_POST=track_post;s.Handler.do_GET=track_get;s.Handler.write=track_write
  srv=s.ManagedServer(0,runs);th=threading.Thread(target=srv.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{srv.server_port}';dbg=free()
  c=subprocess.Popen(['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost','--remote-debugging-address=127.0.0.1',f'--remote-debugging-port={dbg}','--remote-allow-origins=*',f'--user-data-dir={td}/chrome','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=dict(os.environ,HOME=str(home)))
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
   raise RuntimeError('UI wait failed '+x+' '+str(js('document.body.innerText'))[:500])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def fill(value):
   js('$(\"source\").value='+json.dumps(SOURCE)+';$(\"source\").dispatchEvent(new Event("input",{bubbles:true}));$(\"text\").value='+json.dumps(value)+';$(\"text\").dispatchEvent(new Event("input",{bubbles:true}));')
  def shot(name):(out/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  def fresh():click('#refresh');wait('$(\"notice\").textContent===\"状态已读取。\" && !$(\"create\").disabled')
  def new_session():
   click('#new-session-check');click('#new-session');wait('$(\"notice\").textContent===\"操作完成：空白会话\"')
  def no_writes(state):
   session=runs/state['session_id']
   return not list((session/'events').glob('*.json')) and not (session/'nucleus-real-run-public-input').exists()
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1060,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});wait('$(\"notice\").textContent===\"状态已读取。\"')
  initial=snap();assert initial['state'] is None
  for name,value in BAD:
   fill(value);before=len(requests);check[name+'_client_base_pass']=js('$(\"text-guidance\").textContent.includes(\"基础检查通过\") && !$(\"create\").disabled')
   click('#create')
   if a.mode=='old':
    wait('$(\"notice\").textContent.includes(\"未能确认当前状态\")')
    check[name+'_locked_after_definite_rejection']=js('$(\"verified\").textContent===\"未知\" && $(\"text\").disabled && $(\"create\").disabled && !$(\"refresh\").disabled')
    check[name+'_exactly_one_post_no_auto_get']=requests[before:]==['/api/create']
    if name=='code_brackets':shot('01-old-locked.png')
    fresh();check[name+'_manual_refresh_retains_draft']=js('$(\"text\").value==='+json.dumps(value))
   else:
    wait('$(\"notice\").textContent.includes(\"已重新核实同一空白会话\")')
    check[name+'_definite_rejection_auto_verified_editable']=js('$(\"verified\").textContent!==\"未知\" && !$(\"text\").disabled && !$(\"create\").disabled && $(\"advance\").disabled && !$(\"send-check\").checked')
    check[name+'_exactly_one_post_one_get']=requests[before:]==['/api/create','GET/status']
    check[name+'_draft_exact']=js('$(\"source\").value==='+json.dumps(SOURCE)+' && $(\"text\").value==='+json.dumps(value))
    if name=='code_brackets':shot('01-new-editable.png')
   check[name+'_no_durable_event_or_preview']=snap()['state'] is None and no_writes(initial)
   check[name+'_real_http400']=wire[-1]['status']==400
   if a.mode=='new':check[name+'_typed']=wire[-1]['code']=='input_rejected_before_write'
  if a.mode=='new':
   # Re-read failure must retain draft but fail closed, without submission retry.
   fill(BAD[0][1]);before=len(requests);fault['next']='unavailable';click('#create')
   wait('$(\"notice\").textContent.includes(\"未能确认当前状态\")')
   check['automatic_status_failure_still_unknown']=js('$(\"verified\").textContent===\"未知\" && $(\"create\").disabled && $(\"advance\").disabled && !$(\"refresh\").disabled')
   check['automatic_status_failure_no_retry']=requests[before:]==['/api/create','GET/status'] and no_writes(initial)
   check['automatic_status_failure_retains_exact_draft']=js('$(\"text\").value==='+json.dumps(BAD[0][1]))
   fresh()
   # A separate genuine HTTP create before status confirmation must not be
   # mistaken for the rejected operation or reopen the now-created form.
   before=len(requests);fault['next']='preview';click('#create');wait('$(\"notice\").textContent.includes(\"未能确认当前状态\")')
   check['concurrent_preview_still_unknown']=js('$(\"verified\").textContent===\"未知\" && $(\"create\").disabled && $(\"advance\").disabled')
   check['concurrent_preview_no_retry']=requests[before:]==['/api/create','GET/status','/api/create']
   check['concurrent_preview_actual_other_input']=snap()['state']['text']==GOOD
   click('#refresh');wait('$(\"notice\").textContent===\"状态已读取。\"')
   check['explicit_refresh_shows_real_other_preview_no_consent']=js('$(\"text\").value==='+json.dumps(GOOD)+' && !$(\"send-check\").checked && $(\"advance\").disabled')
   new_session();before_state=snap();fill(BAD[0][1]);before=len(requests);fault['next']='switch';click('#create');wait('$(\"notice\").textContent.includes(\"未能确认当前状态\")')
   check['concurrent_switch_still_unknown']=js('$(\"verified\").textContent===\"未知\" && $(\"text\").disabled && $(\"create\").disabled && $(\"advance\").disabled')
   check['concurrent_switch_no_retry']=requests[before:]==['/api/create','GET/status','/api/new-session'] and snap()['session_id']!=before_state['session_id'] and no_writes(before_state)
   fresh();check['manual_refresh_switch_clears_prior_draft_no_consent']=js('$(\"text\").value===\"\" && $(\"source\").value===\"\" && !$(\"send-check\").checked && $(\"advance\").disabled')
  if a.mode=='new':
   fill(GOOD);fault['post']='after_create';before=len(requests);click('#create');wait('document.getElementById("notice").textContent.includes("未能确认当前状态")')
   check['untyped_after_write_error_really_persisted_preview']=snap()['state']['phase']=='preview' and snap()['state']['text']==GOOD
   check['untyped_after_write_error_no_autoget_or_retry']=requests[before:]==['/api/create'] and wire[-1]['status']==400 and wire[-1]['code'] is None
   check['untyped_after_write_error_remains_fail_closed']=js('document.getElementById("verified").textContent==="未知" && document.getElementById("text").disabled && document.getElementById("create").disabled && document.getElementById("advance").disabled && !document.getElementById("refresh").disabled')
   click('#refresh');wait('document.getElementById("notice").textContent==="状态已读取。"')
   check['manual_read_after_uncertain_write_exact_no_consent']=js('document.getElementById("text").value==='+json.dumps(GOOD)+' && !document.getElementById("send-check").checked && document.getElementById("advance").disabled')
   new_session()
  fill(GOOD);before=len(requests);click('#create');wait('$(\"notice\").textContent===\"操作完成：preview\"')
  current=snap();check['corrected_preview_exact_no_consent']=current['state']['text']==GOOD and js('!$(\"send-check\").checked && $(\"advance\").disabled') and requests[before:]==['/api/create']
  check['zero_model_or_approval_artifacts']=not any(list(runs.rglob(n)) for n in ('started.json','model-result.json','approved.json')) and not any(x in ('/api/advance','/api/approve') for x in requests)
  shot('02-valid-preview.png')
 finally:
  s.Handler.do_POST=orig_post;s.Handler.do_GET=orig_get;s.Handler.write=orig_write
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
  check['isolated_workers_stopped']=bool(srv and th and not th.is_alive() and c and c.poll() is not None)
report={'mode':a.mode,'checks':check,'http_requests':requests,'create_wire':wire,'checks_passed':sum(check.values()),'checks_total':len(check)}
(out/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False,indent=2));assert all(check.values()),check

