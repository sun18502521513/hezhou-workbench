"""Deterministic small local restart regression, no model or approval."""
import json,pathlib,socket,subprocess,time,urllib.request,uuid
P=pathlib.Path(__file__).resolve().parent
with socket.socket() as x:x.bind(('127.0.0.1',0));port=x.getsockname()[1]
label='restart-'+uuid.uuid4().hex
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def start(p=port):
 return subprocess.Popen(['/usr/bin/python3','-B','-S',str(P/'server.py'),str(p),label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def get():
 for _ in range(100):
  try:return json.loads(opener.open(f'http://127.0.0.1:{port}/api/status',timeout=1).read())
  except Exception:time.sleep(.05)
 raise RuntimeError('read failed')
def stop(p):
 if p.poll() is None:p.terminate();p.wait(timeout=10)
checks={};p=start()
try:
 a=get();checks['first_read']=a['state'] is None
 # Another server with distinct port but same session must fail due to lock.
 with socket.socket() as x:x.bind(('127.0.0.1',0));port2=x.getsockname()[1]
 competing=start(port2)
 try:checks['exclusive_session_lock']=competing.wait(timeout=3)!=0
 finally:stop(competing)
finally:stop(p)
p=start()
try:
 b=get();checks['same_port_restart']=b['state'] is None and b['token']!=a['token']
 checks['no_model_dispatched']=not (P/'runs'/label/'started.json').exists()
finally:stop(p)
print(json.dumps(checks,indent=2));assert all(checks.values())
