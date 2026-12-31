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
out=P/'qa-public-text-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-input-guidance-') as td:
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
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1200,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready();type_text('#source',SOURCE)
  if baseline:
   fill(ZH400)
   checks['old_accepts_400_han_input_visually']=js('$("text").value.length===400 && !$("create").disabled')
   checks['old_missing_byte_counter']=js('!document.getElementById("text-budget")')
   checks['baseline_actual_1200_utf8_bytes']=len(ZH400.encode())==1200
   shot('01-baseline-no-byte-guidance.png')
   click('#create');wait('$("notice").textContent.includes("未能确认当前状态")')
   checks['old_click_sends_real_create_http']=requests==['/api/create']
   checks['old_invalid_preview_enters_unknown_and_disables_form']=js('$("verified").textContent==="未知" && $("text").disabled && !$("refresh").disabled')
   checks['old_no_event_no_preview']=get(url+'/api/status')['state'] is None and not list(runs.rglob('input.json'))
   shot('02-baseline-invalid-requires-refresh.png')
   click('#refresh');ready();checks['old_user_must_refresh_to_edit']=js('!$("text").disabled && $("text").value.length===400')
  else:
   cases=[
    ('too_short',SHORT,39,39,'40–500'),
    ('han400',ZH400,400,1200,'1000'),
    ('han1001',ZH1001,335,1001,'1000'),
    ('outer_space',' '+ASCII40,41,41,'首尾'),
    ('too_many_lines',MANY_LINES,54,54,'换行'),
    ('fullwidth_punctuation',NFKC,41,43,'兼容'),
    ('decomposed_combining',COMBINED,41,42,'兼容'),
    ('emoji_codepoint',EMOJI,41,124,'符号'),
    ('too_long','G'*501,501,501,'40–500')]
   for name,value,n,b,reason in cases:
    fill(value);before=len(requests);wait('$("text-budget").textContent.includes('+json.dumps(str(n)+' / 500')+')')
    viewed=js('({text:$("text").value,budget:$("text-budget").textContent,hint:$("text-guidance").textContent})')
    checks[name+'_exact_count_and_original']=viewed['text']==value and str(n)+' / 500' in viewed['budget'] and str(b)+' / 1000' in viewed['budget'] and reason in viewed['hint']
    click('#create');wait('$("notice").textContent.includes("未向服务发送")')
    checks[name+'_blocked_locally_no_http_editable']=len(requests)==before and js('!$("text").disabled && $("text").value==='+json.dumps(value)+' && !$("create").disabled') and get(url+'/api/status')['state'] is None
    if name=='han400':shot('03-candidate-byte-guidance-local-block.png')
    if name=='emoji_codepoint':shot('04-candidate-emoji-count.png')
   # Valid boundaries and manually corrected Unicode use real HTTP create.
   for i,(name,value,n,b) in enumerate([('ascii_min',ASCII40,40,40),('ascii_max',ASCII500,500,500),('han999',ZH999,333,999),('han1000',ZH1000,334,1000),('precomposed',PRECOMPOSED,40,41),('punctuation_corrected','G'*40+',',41,41)]):
    if i:new_session()
    fill(value);wait('$("text-budget").textContent.includes('+json.dumps(str(n)+' / 500')+')')
    checks[name+'_counts_exact']=js('$("text-budget").textContent.includes('+json.dumps(str(b)+' / 1000')+') && $("text-guidance").textContent.includes("基础检查")')
    checks[name+'_genuine_http_preview_exact']=actual_preview(value)
    checks[name+'_requires_new_explicit_consent']=js('!$("send-check").checked && $("advance").disabled')
    if name=='han1000':shot('05-candidate-real-1000B-preview.png')
   # The independent server remains authoritative; bypassing local form guidance does not pass.
   new_session()
   current=get(url+'/api/status');session=runs/current['session_id']
   for name,text in [('over_byte',ZH1001),('emoji',EMOJI),('nfkc',NFKC),('short',SHORT),('long','G'*501),('space',' '+ASCII40),('lines',MANY_LINES),('hex_like','A'*40),('control',ASCII40+'\x00')]:
    code,_=post(url,'create',current,{'source_url':SOURCE,'text':text})
    checks['server_still_rejects_'+name]=code==400 and not list((session/'events').glob('*.json')) and get(url+'/api/status')['state'] is None
   checks['no_model_or_approval_http_requests']=not any(x in ('/api/advance','/api/approve') for x in requests)
   checks['all_model_and_approval_artifacts_absent']=not list(runs.rglob('started.json')) and not list(runs.rglob('model-result.json')) and not list(runs.rglob('approved.json'))
   # Private screenshot no personal input; all content used here is synthetic.
 finally:
  s.Handler.do_POST=original_post
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:srv.shutdown();srv.server_close();th.join(3)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
