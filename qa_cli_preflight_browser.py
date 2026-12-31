"""Isolated browser / HTTP test: no native dispatch. Temporarily points the
process-local provider path at a nonexistent or non-executable fixture.
Never changes system applications and never runs the real provider."""
import argparse,hashlib,json,pathlib,socket,subprocess,tempfile,threading,time,urllib.request,urllib.error,uuid,os
import websocket
import public_input_server as s
P=pathlib.Path(__file__).resolve().parent
arg=argparse.ArgumentParser();arg.add_argument('--baseline-assets',type=pathlib.Path);arg.add_argument('--existing-approved-public-sample',type=pathlib.Path);a=arg.parse_args()
baseline=a.baseline_assets is not None
if baseline:s.HERE=a.baseline_assets.resolve()
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
TEXT='The documented Path read_text method returns a decoded string representing the contents of the target file.'
def free():
 with socket.socket() as t:t.bind(('127.0.0.1',0));return t.getsockname()[1]
def start(root,managed=True,port=0):
 srv=s.ManagedServer(port,root) if managed else s.Server(port,root)
 th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
 return srv,th,f'http://127.0.0.1:{srv.server_port}'
def stop(srv,th):
 srv.shutdown();srv.server_close()
 if not srv.lock.closed:srv.lock.close()
 th.join(3)
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(url):return json.loads(opener.open(url,timeout=10).read())
def post(url,action,old,extra):
 data={'revision':old['revision'],'event_id':uuid.uuid4().hex,**extra};headers={'Origin':url,'Content-Type':'application/json','X-Workspace-Token':old['token']}
 if old.get('managed'):headers['X-Session-ID']=old['session_id']
 req=urllib.request.Request(url+'/api/'+action,data=json.dumps(data).encode(),headers=headers,method='POST')
 try:
  with opener.open(req,timeout=10) as r:return r.status,json.loads(r.read())
 except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
def digest_files(root):
 return {str(x.relative_to(root)):hashlib.sha256(x.read_bytes()).hexdigest() for x in root.rglob('*') if x.is_file()}
checks={};srv=th=None;c=ws=None;original_cli=s.doc.n.CLI
out=P/'qa-cli-preflight-private';out.mkdir(mode=0o700,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='hezhou-cli-preflight-') as td:
 root=pathlib.Path(td).resolve();runs=root/'runs';missing=root/'nonexistent-provider';nonexec=root/'not-executable';nonexec.write_text('not a provider\n');nonexec.chmod(0o600)
 try:
  s.doc.n.CLI=str(missing)
  srv,th,url=start(runs);dbg=free()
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
   raise RuntimeError('UI wait failed: '+x+' '+str(js('document.body?.innerText'))[:500])
  def click(sel):
   cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
   x,y=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
   for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':x,'y':y,'button':'left','clickCount':1})
  def type_text(sel,value):click(sel);cmd('Input.insertText',{'text':value})
  def shot(name):
   import base64
   (out/name).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
  def ready():wait('$("notice").textContent==="状态已读取。"')
  cmd('Page.enable');cmd('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1200,'deviceScaleFactor':1,'mobile':False});cmd('Page.navigate',{'url':url});ready()
  checks['provider_fixture_really_missing']=not missing.exists()
  initial=get(url+'/api/status')
  type_text('#source',SOURCE);type_text('#text',TEXT);click('#create');wait('$("notice").textContent==="操作完成：preview"')
  preview=get(url+'/api/status');session=runs/preview['session_id'];workspace=session/'nucleus-real-run-public-input'
  checks['valid_preview_created_without_provider']=preview['state']['phase']=='preview' and preview['state']['text']==TEXT
  original=digest_files(workspace);extra={'input_hash':preview['state']['input_hash'],'consent':s.doc.CONSENT}
  if baseline:
   checks['old_enables_consent_with_missing_file']=js('!$("send-check").disabled')
   click('#send-check');checks['old_enables_send_with_missing_file']=js('!$("advance").disabled')
   shot('01-baseline-missing-file-send-enabled.png')
   click('#advance');wait('$("notice").textContent.includes("未能确认当前状态")')
   old=get(url+'/api/status')
   checks['old_persists_intent_despite_no_provider']=(session/'started.json').is_file()
   checks['old_marks_known_missing_as_uncertain_failed']=old['state']['phase']=='failed' and old['state']['model_receipt']['status']=='dispatch_unconfirmed'
   checks['old_never_produced_native_result']=not (workspace/'model-result.json').exists()
   s.doc.n.CLI=original_cli
   # No new provider call: simply inspect after restore.
   old2=get(url+'/api/status');checks['old_cannot_recover_same_preview']=old2['state']['phase']=='failed'
   click('#refresh');ready();shot('02-baseline-irreversible-failure.png')
  else:
   checks['missing_cli_explicit_status']=preview['provider_file_available'] is False and js('$("provider-status").textContent.includes("未找到")')
   checks['missing_cli_disables_model_consent_and_send']=js('$("send-check").disabled && $("advance").disabled && !$("new-session-check").disabled')
   checks['missing_cli_preserves_preview_source_and_hash']=js('$("tasks").innerText.includes('+json.dumps(preview['state']['input_hash'])+')')
   shot('03-candidate-preview-missing-cli.png')
   code,_=post(url,'advance',preview,extra)
   checks['direct_missing_provider_rejected_without_event']=code==409 and not (session/'started.json').exists() and len(list((session/'events').glob('*.json')))==1
   checks['preview_bytes_unchanged_after_missing_provider_rejection']=original==digest_files(workspace) and get(url+'/api/status')['state']==preview['state']
   s.doc.n.CLI=str(nonexec)
   click('#refresh');ready()
   checks['nonexecutable_file_treated_unavailable']=not os.access(nonexec,os.X_OK) and get(url+'/api/status')['provider_file_available'] is False and js('$("send-check").disabled')
   s.doc.n.CLI=original_cli
   assert pathlib.Path(original_cli).is_file() and os.access(original_cli,os.X_OK)
   click('#refresh');ready()
   restored=get(url+'/api/status')
   checks['real_executable_file_recognized_without_call']=restored['provider_file_available'] is True
   checks['same_preview_enabled_after_refresh_and_consent_not_inherited']=restored['state']==preview['state'] and js('!$("send-check").disabled && !$("send-check").checked && $("advance").disabled')
   checks['file_presence_not_login_claim']=js('$("provider-status").textContent.includes("不代表已登录")')
   shot('04-candidate-original-preview-recovered.png')
   # Availability disappears AFTER an authenticated browser has freshly read it.
   click('#send-check');checks['explicit_checkbox_required_when_ready']=js('!$("advance").disabled')
   s.doc.n.CLI=str(missing)
   click('#advance');wait('$("notice").textContent.includes("未能确认当前状态")')
   checks['stale_ready_snapshot_cannot_record_dispatch']=not (session/'started.json').exists() and len(list((session/'events').glob('*.json')))==1 and get(url+'/api/status')['state']==preview['state']
   click('#refresh');ready()
   checks['stale_rejection_recovery_still_preview']=js('$("send-check").disabled && !$("send-check").checked && $("advance").disabled')
   # Old real report remains readable/downloadable with provider absent.
   if a.existing_approved_public_sample:
    receipt=a.existing_approved_public_sample.resolve();before=digest_files(receipt)
    assert (receipt/'server.lock').is_file() and (receipt/'started.json').is_file() and (receipt/'approved.json').is_file()
    stop(srv,th);srv=th=None;srv,th,url=start(receipt,managed=False);cmd('Page.navigate',{'url':url});ready()
    old=get(url+'/api/status');checks['old_authentic_pass_with_missing_provider']=old['state']['phase']=='PASS' and old['provider_file_available'] is False and js('$("verified").textContent==="PASS" && !$("download-report").disabled')
    download=root/'downloads';download.mkdir()
    try:cmd('Browser.setDownloadBehavior',{'behavior':'allow','downloadPath':str(download)})
    except RuntimeError:cmd('Page.setDownloadBehavior',{'behavior':'allow','downloadPath':str(download)})
    click('#download-report');wait('$("download-status").textContent.includes("SHA-256 校验通过")')
    for _ in range(100):
     ff=list(download.glob('*.txt'))
     if len(ff)==1:break
     time.sleep(.1)
    else:raise RuntimeError('no actual download')
    checks['old_actual_browser_report_sha_match_without_provider']=hashlib.sha256(ff[0].read_bytes()).hexdigest()==old['state']['proof']['sha256']
    checks['old_original_receipt_bytes_unchanged']=before==digest_files(receipt)
    shot('05-candidate-old-report-without-cli.png')
   checks['new_local_session_zero_native_or_approval_artifacts']=not list(runs.rglob('model-result.json')) and not list(runs.rglob('started.json')) and not list(runs.rglob('approved.json'))
 finally:
  s.doc.n.CLI=original_cli
  if ws:ws.close()
  if c:c.terminate();c.wait(timeout=10)
  if srv:stop(srv,th)
(out/('baseline-checks.json' if baseline else 'candidate-checks.json')).write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));assert all(checks.values()),checks
