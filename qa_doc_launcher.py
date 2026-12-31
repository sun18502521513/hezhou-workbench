# coding: utf-8
"""Local docs startup/stop and persistence without dispatching a model."""
import os,sys,socket,subprocess,time,json,pathlib,http.client,selectors,uuid,hashlib
P=pathlib.Path(__file__).resolve().parent
def free():
 with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def launch(port,label):
 return subprocess.Popen([str(P/'核舟公开文档.command'),'--no-open','--port',str(port),'--session',label],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
def readready(p):
 with selectors.DefaultSelector() as sel:
  sel.register(p.stdout,selectors.EVENT_READ);data=b'';end=time.monotonic()+18
  while time.monotonic()<end:
   if sel.select(.2):
    b=os.read(p.stdout.fileno(),8192)
    if not b:break
    data+=b
    for line in data.splitlines():
     if line.startswith(b'READY '):return json.loads(line[6:])
 raise RuntimeError(data.decode('utf8','replace'))
def get(port,path='/api/status'):
 c=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
 try:c.request('GET',path);r=c.getresponse();assert r.status==200;return json.loads(r.read()) if path=='/api/status' else r.read()
 finally:c.close()
def stop(p):
 if p.poll() is None:os.killpg(p.pid,15);p.wait(timeout=12)
def closed(port):
 with socket.socket() as s:s.settimeout(.5);return s.connect_ex(('127.0.0.1',port))!=0
checks={};port=free();label='doc-launch-'+uuid.uuid4().hex;p=launch(port,label)
try:
 checks['new_docs_command_ready']=readready(p)['phase']=='empty' and get(port)['state'] is None
 checks['real_docs_form_served']=b'id="send-check"' in get(port,'/') and b'<datalist id="sources">' in get(port,'/')
 checks['no_auto_model']=not (P/'runs'/label/'started.json').exists()
 dup=launch(port,label)
 try:out=dup.communicate(timeout=15)[0].decode();checks['port_conflict_denied']=dup.returncode!=0 and '已被占用' in out
 finally:stop(dup)
finally:stop(p)
checks['service_stopped']=closed(port)
p=launch(port,label)
try:checks['same_port_resume_no_model']=readready(p)['phase']=='empty' and not (P/'runs'/label/'started.json').exists()
finally:stop(p)
print(json.dumps(checks,indent=2));assert all(checks.values())
