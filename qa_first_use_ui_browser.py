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
out=P/'qa-first-ui-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-first-ui-') as td:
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
  checks["no_horizontal_overflow_desktop"]=js("document.documentElement.scrollWidth<=innerWidth")
  if baseline:
   checks["old_no_example_action"]=js('!document.getElementById("example")')
   checks["old_session_before_input"]=js('document.getElementById("session-controls").getBoundingClientRect().top<document.getElementById("source").getBoundingClientRect().top')
   shot("01-old-desktop.png");dimensions(390,844);shot("02-old-mobile.png")
   checks["old_mobile_primary_create_below_fold"]=not visible("#create")
  else:
   example="Python 标准库的 JSON 模块可以在 Python 对象和 JSON 文本之间转换数据。读取 JSON 文本后会得到相应的 Python 对象,也可以把常见的字典和列表转换成 JSON 文本。"
   source="https://docs.python.org/3.12/library/json.html"
   checks["example_action_first_screen_desktop"]=visible("#example") and not visible("#session-controls") and not visible("#receipt")
   checks["steps_desktop"]=visible("#step1") and visible("#step2") and visible("#step3") and js('$("step1").getAttribute("aria-current")==="step"')
   shot("03-new-desktop.png")
   dimensions(390,844)
   checks["example_action_first_screen_mobile"]=visible("#example") and not visible("#session-controls")
   checks["no_horizontal_overflow_mobile"]=js("document.documentElement.scrollWidth<=innerWidth")
   shot("04-new-mobile.png")
   dimensions(1440,900)
   type_text("#text","Keep my unsent draft exactly as entered")
   checks["nonempty_draft_example_disabled"]=js('$("example").disabled&&$("text").value==="Keep my unsent draft exactly as entered"')
   js('$("text").value="";$("text").dispatchEvent(new Event("input",{bubbles:true}))')
   before=len(requests);click("#example")
   checks["example_only_fills_no_post"]=len(requests)==before and js('({source:$("source").value,text:$("text").value})')=={"source":source,"text":example} and get(url+"/api/status")["state"] is None
   checks["example_exact_valid_sample_100_204"]=len(example)==100 and len(example.encode())==204 and js('$("source").getAttribute("aria-invalid")==="false" && $("text-guidance").textContent.includes("基础检查通过")')
   checks["second_click_cannot_overwrite"]=js('$("example").disabled')
   checks["next_step_helper_visible_on_fill"]=visible("#preview-helper") and js('$("preview-helper").textContent.includes("创建本地预览")')
   shot("05-example-filled.png")
   checks["example_real_preview"]=actual_preview(example)
   checks["preview_helper_cleared_after_create"]=js('$("preview-helper").hidden')
   checks["stage2_active_and_no_automatic_consent"]=js('$("step2").getAttribute("aria-current")==="step" && !$("send-check").checked && $("advance").disabled && $("stage-message").textContent.includes("到这里即可结束")')
   checks["no_model_approval_requests"]=requests==["/api/create"] and not list(runs.rglob("started.json")) and not list(runs.rglob("model-result.json")) and not list(runs.rglob("approved.json"))
   shot("06-preview-stage2.png")
   click("#new-session-check");click("#new-session");wait('$("notice").textContent==="操作完成：空白会话"')
   checks["new_session_restores_first_step"]=js('$("step1").getAttribute("aria-current")==="step" && !$("example").disabled && !$("send-check").checked') and get(url+"/api/status")["state"] is None
   checks["new_session_real_no_model"]=requests==["/api/create","/api/new-session"]
 finally:
  s.Handler.do_POST=original_post
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
