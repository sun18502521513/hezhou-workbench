"""Browser QA; requires explicit --run-one-native to dispatch one real model task."""
import argparse,base64,hashlib,json,pathlib,socket,subprocess,time,urllib.request,urllib.error,uuid
import websocket
P=pathlib.Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--run-one-native',action='store_true',required=True,help='one native dispatch and exact approved local evidence write; no automatic retry')
a=parser.parse_args()
label='qa-'+uuid.uuid4().hex;QA=P/('qa-'+label);QA.mkdir(mode=0o700);session=P/'runs'/label
chrome='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
def free():
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));return sock.getsockname()[1]
port=free();dbg=free();url=f'http://127.0.0.1:{port}'
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def get(u=url+'/api/status'):return json.loads(opener.open(u,timeout=100).read())
def start():
    p=subprocess.Popen(['/usr/bin/python3','-B','-S',str(P/'server.py'),str(port),label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:get();return p
        except Exception:time.sleep(.12)
    p.terminate();raise RuntimeError('server start failed; never retry model')
def stop(p):
    if p and p.poll() is None:p.terminate();p.wait(timeout=20)
def post(endpoint,data,token=None,origin=url):
    if token is None:token=get()['token']
    req=urllib.request.Request(url+'/api/'+endpoint,data=json.dumps(data).encode(),headers={'Origin':origin,'X-Workspace-Token':token,'Content-Type':'application/json'},method='POST')
    try:
        with opener.open(req,timeout=100) as r:return r.status,json.loads(r.read())
    except urllib.error.HTTPError as e:return e.code,json.loads(e.read())
def payload(status,**kwargs):return dict(revision=status['revision'],event_id=uuid.uuid4().hex,**kwargs)
def clean(x):return {k:v for k,v in x.items() if k!='token'}
def read_event(action):
    rows=[json.loads(f.read_text()) for f in (session/'events').glob('*.json')]
    matches=[r['payload'] for r in rows if r['action']==action];assert len(matches)==1
    return matches[0]
checks={};s=c=ws=None
try:
    s=start();start_status=get();assert start_status['state'] is None
    checks['invalid_origin_403']=post('create',payload(start_status),origin='https://invalid.example')[0]==403
    checks['invalid_token_403']=post('create',payload(start_status),token='invalid')[0]==403
    checks['invalid_fields_400']=post('create',payload(start_status,command='ls'))[0]==400
    checks['invalid_revision_409']=post('create',dict(revision='invalid',event_id=uuid.uuid4().hex))[0]==409
    c=subprocess.Popen([chrome,'--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-features=Translate,OptimizationHints','--remote-debugging-address=127.0.0.1',f'--remote-debugging-port={dbg}','--remote-allow-origins=*',f'--user-data-dir={QA}/chrome-profile','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(100):
        try:tabs=get(f'http://127.0.0.1:{dbg}/json');break
        except Exception:time.sleep(.15)
    else:raise RuntimeError('isolated chrome unavailable')
    ws=websocket.create_connection(tabs[0]['webSocketDebuggerUrl'],timeout=120,suppress_origin=True)
    seq=0
    def cmd(method,params={}):
        global seq
        seq+=1;i=seq;ws.send(json.dumps({'id':i,'method':method,'params':params}))
        while True:
            r=json.loads(ws.recv())
            if r.get('id')==i:
                if 'error'in r:raise RuntimeError(r)
                return r.get('result',{})
    def js(expr):return cmd('Runtime.evaluate',{'expression':expr,'returnByValue':True})['result'].get('value')
    def wait(expr,seconds=20):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            if js(expr):return
            time.sleep(.15)
        raise RuntimeError('UI waiting failed: '+expr+' '+str(js('document.body.innerText'))[:600])
    def size(w,h):cmd('Emulation.setDeviceMetricsOverride',{'width':w,'height':h,'deviceScaleFactor':1,'mobile':False})
    def click(sel):
        cmd('Runtime.evaluate',{'expression':f'document.querySelector({json.dumps(sel)}).scrollIntoView({{block:"center"}})'})
        pos=js(f'(()=>{{let r=document.querySelector({json.dumps(sel)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]}})()')
        for t in ('mousePressed','mouseReleased'):cmd('Input.dispatchMouseEvent',{'type':t,'x':pos[0],'y':pos[1],'button':'left','clickCount':1})
    def shot(n):(QA/n).write_bytes(base64.b64decode(cmd('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']))
    cmd('Page.enable');size(1440,900);cmd('Page.navigate',{'url':url});wait('document.getElementById("notice").textContent.includes("读取")');shot('01-before.png')
    click('#create');wait('document.getElementById("workspace").textContent.startsWith("nucleus-real-run-")')
    ready=get();checks['ui_real_task_registered']=ready['state']['phase']=='ready'
    # Dispatch once, through real browser UI. Do not retry if it fails or timeouts.
    click('#advance');wait('!!document.querySelector("#approval-check") || document.getElementById("notice").textContent.includes("拒绝") || document.getElementById("tasks").innerText.includes("停止")',seconds=100)
    pending=get();(QA/'pending-status.json').write_text(json.dumps(clean(pending),ensure_ascii=False,indent=2))
    if pending['state']['phase']!='awaiting_approval':
        shot('02-model-failed.png');raise RuntimeError('real provider did not return approved schema; preserved, NO-GO, no retry')
    checks['native_model_and_no_tool_events']=pending['state']['model']['model_mode']=='native_subscription_cli' and pending['state']['model']['observed_tool_events']==0
    checks['one_dispatch_intent']=(session/'started.json').is_file()
    checks['approval_initially_disabled']=bool(js('document.querySelector(".approval button").disabled'))
    shot('02-approval.png')
    corehash=pending['state']['hash']
    checks['wrong_hash_rejected']=post('approve',payload(pending,role='real',hash='0'*64))[0]==400
    checks['wrong_role_rejected']=post('approve',payload(pending,role='other',hash=corehash))[0]==400
    checks['second_native_dispatch_rejected']=post('advance',payload(pending))[0]==400
    advance_event=read_event('/api/advance')
    code,rep=post('advance',advance_event);checks['dispatch_replay_no_new_call']=code==200 and rep['replay'] is True and rep['revision']==pending['revision']
    # Restart at approval boundary: persisted exact model result and hash, no re-run.
    model_path=session/'nucleus-real-run-public-r04'/'model-result.json'
    model_sha=hashlib.sha256(model_path.read_bytes()).hexdigest();model_stat=model_path.stat().st_mtime_ns
    stop(s);s=start();after=get();checks['restart_recovers_pending_original_hash']=after['state']['phase']=='awaiting_approval' and after['state']['hash']==corehash and after['state']['model']==pending['state']['model']
    checks['restart_token_rotates']=after['token']!=pending['token']
    cmd('Page.reload');wait('!!document.querySelector("#approval-check")')
    click('#approval-check');click('.approval button');wait('document.getElementById("verified").textContent==="PASS" || document.getElementById("notice").textContent.includes("拒绝")',seconds=100)
    complete=get();(QA/'final-status.json').write_text(json.dumps(clean(complete),ensure_ascii=False,indent=2));assert complete['state']['phase']=='PASS'
    proof=complete['state']['proof'];checks['browser_approval_pass']=bool(js('document.getElementById("verified").textContent==="PASS"'))
    paths=list((session/'nucleus-real-run-public-r04'/'.agent-core').glob('p-*/evidence.txt'));assert len(paths)==1
    path=paths[0];raw=path.read_bytes()
    checks['artifact_sha_matches']=hashlib.sha256(raw).hexdigest()==proof['sha256'] and len(raw)==proof['bytes'] and raw==complete['state']['report'].encode()
    checks['real_model_unchanged_after_approval']=hashlib.sha256(model_path.read_bytes()).hexdigest()==model_sha and model_path.stat().st_mtime_ns==model_stat
    approve_event=read_event('/api/approve')
    code,rep=post('approve',approve_event);checks['approval_exact_replay_no_duplication']=code==200 and rep['replay'] is True and rep['revision']==complete['revision']
    checks['second_approval_rejected']=post('approve',payload(complete,role='real',hash=corehash))[0]==400
    checks['end_native_dispatch_rejected']=post('advance',payload(complete))[0]==400
    checks['core_approval_single_event']=sum(e['type']=='approve' for e in complete['state']['events'])==1
    shot('03-pass.png')
    for w in (360,390):
        size(w,844);cmd('Runtime.evaluate',{'expression':'scrollTo(0,0)'});time.sleep(.2);checks[f'no_overflow_{w}']=bool(js('document.documentElement.scrollWidth<=innerWidth'));shot(f'{w}-mobile.png')
    stop(s);s=start();restored=get();checks['restart_recovers_PASS']=restored['state']['phase']=='PASS' and restored['state']['proof']==proof
    checks['one_real_model_persisted']=hashlib.sha256(model_path.read_bytes()).hexdigest()==model_sha and model_path.stat().st_mtime_ns==model_stat and len([p for p in (session/'events').glob('*.json') if json.loads(p.read_text())['action']=='/api/advance'])==1
    # Deliberately tamper only this QA session's exact evidence, restore it immediately.
    try:
        path.write_bytes(raw+b'TAMPER-QA');damaged=get();checks['tamper_cannot_display_PASS']=damaged['state']['phase']=='failed';checks['damaged_no_redispatch']=post('advance',payload(damaged))[0]==400
    finally:path.write_bytes(raw)
    checks['restored_original_exact_pass']=get()['state']['phase']=='PASS'
    print(json.dumps(checks,indent=2));assert all(checks.values())
finally:
    (QA/'checks.json').write_text(json.dumps(checks,indent=2));print('QA evidence:',QA,flush=True)
    if ws:ws.close()
    if c:stop(c)
    stop(s)
