# coding: utf-8
"""Portable default desktop entry and restart of managed selection; no model."""
import pathlib,tempfile,shutil,socket,subprocess,selectors,time,os,http.client,json,uuid
P=pathlib.Path(__file__).resolve().parent
def free():
 with socket.socket() as x:x.bind(('127.0.0.1',0));return x.getsockname()[1]
def ready(p):
 end=time.monotonic()+18;data=b''
 with selectors.DefaultSelector() as sel:
  sel.register(p.stdout,selectors.EVENT_READ)
  while time.monotonic()<end:
   if sel.select(.2):
    chunk=os.read(p.stdout.fileno(),8192)
    if not chunk:break
    data+=chunk
    for line in data.splitlines():
     if line.startswith(b'READY '):return json.loads(line[6:])
 raise RuntimeError(data.decode('utf8','replace')[:600])
def stop(p):
 if p.poll() is None:os.killpg(p.pid,15);p.wait(timeout=12)
def request(port,path='/api/status',data=None,old=None):
 c=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
 try:
  if data is None:c.request('GET',path)
  else:c.request('POST',path,json.dumps(data),{'Origin':f'http://127.0.0.1:{port}','Content-Type':'application/json','X-Workspace-Token':old['token'],'X-Session-ID':old['session_id']})
  r=c.getresponse();assert r.status==200;return json.loads(r.read())
 finally:c.close()
checks={}
with tempfile.TemporaryDirectory(prefix='hezhou-managed-launch-') as td:
 root=pathlib.Path(td)/'清洁目录 Hezhou'
 root.mkdir()
 for name in ('核舟公开文档.command','launcher.py','public_input_server.py','report_delivery.py','session_registry.py','receipt_view.py','public_input.html','public_input.js','public_input.css','server.py'):
  shutil.copy2(P/name,root/name)
 shutil.copytree(P/'core',root/'core',ignore=shutil.ignore_patterns('__pycache__','.agent-core'))
 port=free()
 def launch():return subprocess.Popen([str(root/'核舟公开文档.command'),'--no-open','--port',str(port)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
 p=launch()
 try:
  r=ready(p);d=request(port);checks['default_double_click_managed']=r['session']=='public-doc' and d['managed'] and d['state'] is None
  n=request(port,'/api/new-session',{'revision':d['revision'],'event_id':uuid.uuid4().hex},old=d)
  checks['new_independent_session_via_local_api']=n['session_id']!=d['session_id'] and n['state'] is None
 finally:stop(p)
 def closed():
  with socket.socket() as s:s.settimeout(.5);return s.connect_ex(('127.0.0.1',port))!=0
 checks['terminal_exit_local_server_stopped']=closed()
 p=launch()
 try:
  r=ready(p);d=request(port);checks['restart_ready_reports_actual_current_session']=r['session']==n['session_id'] and d['session_id']==n['session_id'] and len(d['sessions'])==2
  checks['restart_does_not_dispatch']=not list((root/'runs').rglob('started.json')) and not list((root/'runs').rglob('model-result.json'))
 finally:stop(p)
 checks['second_stop_local_server_closed']=closed()
print(json.dumps(checks,indent=2));assert all(checks.values())
