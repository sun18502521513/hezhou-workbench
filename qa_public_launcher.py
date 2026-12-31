# coding: utf-8
"""Portable first-start regression in a temporary clean copy; no model."""
import hashlib,http.client,json,pathlib,selectors,socket,subprocess,time,uuid,os,shutil,tempfile
P=pathlib.Path(__file__).resolve().parent
def free():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]
def start(root,port,session=None):
    args=[str(root/'核舟启动.command'),'--no-open','--port',str(port)]
    if session:args+=['--session',session]
    return subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
def ready(proc):
    deadline=time.monotonic()+18;data=b''
    with selectors.DefaultSelector() as sel:
        sel.register(proc.stdout,selectors.EVENT_READ)
        while time.monotonic()<deadline:
            if sel.select(.2):
                chunk=os.read(proc.stdout.fileno(),8192)
                if not chunk:break
                data+=chunk
                for line in data.splitlines():
                    if line.startswith(b'READY '):return json.loads(line[6:])
    raise RuntimeError('launcher ready failed: '+data.decode('utf8','replace')[:500])
def fetch(port,path='/api/status'):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
    try:
        conn.request('GET',path);r=conn.getresponse();assert r.status==200
        return json.loads(r.read()) if path=='/api/status' else r.read()
    finally:conn.close()
def stop(p):
    if p.poll() is None:
        os.killpg(p.pid,15);p.wait(timeout=12)
def closed(port):
    with socket.socket() as s:s.settimeout(.5);return s.connect_ex(('127.0.0.1',port))!=0
checks={}
with tempfile.TemporaryDirectory(prefix='hezhou-portable-') as td:
    root=pathlib.Path(td)/'Clean 核舟 Workbench'
    root.mkdir()
    for f in ('核舟启动.command','launcher.py','server.py','index.html','app.js','style.css','start.sh'):shutil.copy2(P/f,root/f)
    shutil.copytree(P/'core',root/'core',ignore=shutil.ignore_patterns('__pycache__','.agent-core'))
    port=free();p=start(root,port)
    try:
        r=ready(p);checks['clean_unicode_path_default_ready']=r['session']=='default' and r['phase']=='empty' and not r['model_auto_dispatched']
        d=fetch(port);checks['localhost_actual_UI_served']=b'localhost' not in fetch(port,'/') and b'id="create"' in fetch(port,'/')
        checks['clean_no_model_intent']=d['state'] is None and not (root/'runs/default/started.json').exists()
        duplicate=start(root,port)
        try:
            out=duplicate.communicate(timeout=15)[0].decode();checks['busy_port_no_hijack']=duplicate.returncode!=0 and '已被占用' in out and fetch(port)['revision']==d['revision']
        finally:stop(duplicate)
        another=start(root,free())
        try:
            out=another.communicate(timeout=15)[0].decode();checks['same_session_second_server_denied']=another.returncode!=0 and '没有启动' in out
        finally:stop(another)
    finally:stop(p)
    checks['terminal_exit_stops_own_server']=closed(port)
    p=start(root,port)
    try:
        checks['restart_same_port_and_session']=ready(p)['session']=='default' and fetch(port)['token']!=d['token']
        checks['restart_no_model_intent']=not (root/'runs/default/started.json').exists() and fetch(port)['state'] is None
    finally:stop(p)
    # Explicit alternate local session, not auto created.
    label='session-'+uuid.uuid4().hex;port2=free();p=start(root,port2,label)
    try:checks['explicit_new_session_empty']=ready(p)['session']==label and fetch(port2)['state'] is None
    finally:stop(p)
    checks['both_ports_closed']=closed(port) and closed(port2)
    checks['no_model_or_task_files']=not list((root/'runs').rglob('started.json')) and not list((root/'runs').rglob('model-result.json'))
print(json.dumps(checks,indent=2));assert all(checks.values())
