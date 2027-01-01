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
checks={};srv=th=None;c=ws=None;requests=[];original_post=s.Handler.do_POST
def track(handler):
 requests.append(handler.path);return original_post(handler)
out=P/'qa-compact-ui-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-compact-ui-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs'
 try:
  s.Handler.do_POST=track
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
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':900,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready()
  def visible(sel):
   return js(f'(()=>{{let x=document.querySelector({json.dumps(sel)});if(!x)return false;let r=x.getBoundingClientRect();return !!r.width && !!r.height && r.top>=0 && r.bottom<=innerHeight}})()')
  def dimensions(width,height):
   cmd("Emulation.setDeviceMetricsOverride",{"width":width,"height":height,"deviceScaleFactor":1,"mobile":False})
   js("window.scrollTo(0,0)");time.sleep(.2)
  def metrics():
   return js('(()=>{let c=$("create"),e=$("example"),cr=c.getBoundingClientRect(),er=e.getBoundingClientRect();return {width:innerWidth,height:innerHeight,createTop:Math.round(cr.top),createBottom:Math.round(cr.bottom),exampleTop:Math.round(er.top),exampleBottom:Math.round(er.bottom),createBackground:getComputedStyle(c).backgroundColor,exampleBackground:getComputedStyle(e).backgroundColor}})()')
  observed={}
  checks["no_horizontal_overflow_desktop"]=js("document.documentElement.scrollWidth<=innerWidth")
  observed["desktop"]=metrics()
  shot("01-old-desktop.png" if baseline else "03-new-desktop.png")
  if baseline:
   checks["old_desktop_create_clipped"]=not visible("#create")
   checks["old_two_equal_teal_actions"]=observed["desktop"]["createBackground"]==observed["desktop"]["exampleBackground"]
  else:
   checks["new_desktop_complete_primary_visible"]=visible("#create")
   checks["only_one_teal_primary_desktop"]=observed["desktop"]["createBackground"]!=observed["desktop"]["exampleBackground"] and observed["desktop"]["exampleBackground"]=="rgb(255, 255, 255)"
   checks["sample_and_steps_visible"]=visible("#example") and visible("#step1") and visible("#step2") and visible("#step3")
   checks["advanced_belowfold"]=not visible("#session-controls") and not visible("#receipt")
  dimensions(390,844);observed["mobile390"]=metrics();shot("02-old-mobile.png" if baseline else "04-new-mobile.png")
  if baseline:checks["old_mobile_primary_below_fold"]=not visible("#create")
  else:
   checks["new_mobile_complete_primary_visible"]=visible("#create")
   checks["new_mobile_example_visible"]=visible("#example")
   checks["no_mobile_horizontal_overflow"]=js("document.documentElement.scrollWidth<=innerWidth")
   dimensions(360,800);observed["mobile360"]=metrics();shot("05-new-mobile360.png")
   checks["new_mobile360_nooverflow"]=js("document.documentElement.scrollWidth<=innerWidth")
   checks["new_mobile360_primary_visible"]=visible("#create")
   dimensions(1440,900)
   before=len(requests);click("#create");wait('$("notice").textContent.includes("未向服务发送")')
   checks["empty_create_local_guard"]=len(requests)==before and get(url+"/api/status")["state"] is None
   click("#example");checks["fill_sample_zero_http"]=len(requests)==before and js('$("source").value.includes("json.html") && $("text").value.length===100')
   checks["next_step_after_fill"]=visible("#preview-helper") and js('$("preview-helper").textContent.includes("创建本地预览")')
   shot("06-example-filled.png")
   example=js('$("text").value')
   checks["real_single_preview"]=actual_preview(example) and requests==["/api/create"]
   checks["same_consent_gates"]=js('$("step2").getAttribute("aria-current")==="step" && !$("send-check").checked && $("advance").disabled')
   checks["no_model_approval"]=not list(runs.rglob("started.json")) and not list(runs.rglob("model-result.json")) and not list(runs.rglob("approved.json"))
   shot("07-preview.png")
  (out/("baseline-metrics.json" if baseline else "candidate-metrics.json")).write_text(json.dumps(observed,indent=2)+"\n")
 finally:
  s.Handler.do_POST=original_post
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
