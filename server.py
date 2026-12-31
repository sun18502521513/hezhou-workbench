"""One fixed public-evidence task, real native classifier, original local executor."""
import argparse,fcntl,hashlib,http.server,json,os,pathlib,re,secrets,subprocess,sys,threading,uuid
HERE=pathlib.Path(__file__).resolve().parent
CLI=HERE/'core/v0.6/real_intake.py'
sys.path.insert(0,str(CLI.parent))
import real_intake as ri
ASSETS={'/':('index.html','text/html'),'/app.js':('app.js','text/javascript'),'/style.css':('style.css','text/css')}
def call(work,action,*args):
    p=subprocess.run([sys.executable,'-B','-S',str(CLI),'--workspace',str(work),action,*args],capture_output=True,timeout=90)
    if p.returncode:raise ValueError('核心拒绝或超时，不会自动重试。')
    return json.loads(p.stdout)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def read(p):return json.loads(p.read_text())
def store(p,d):ri.write_new(p,ri.dump(d))
class Server(http.server.ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True  # permit restart on the same loopback port after TIME_WAIT; session still has exclusive flock
    def __init__(self,port,session):
        self.token=secrets.token_hex(32);self.guard=threading.Lock();self.session=session;self.workspace=session/'nucleus-real-run-public-r04'
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',session.name):raise ValueError('invalid session name')
        session.mkdir(mode=0o700,parents=True,exist_ok=True)
        if session.is_symlink() or session.resolve()!=session:raise ValueError('invalid session path')
        self.lock=(session/'server.lock').open('a')
        fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        (session/'events').mkdir(mode=0o700,exist_ok=True)
        super().__init__(('127.0.0.1',port),Handler)
    def state(self):
        w=self.workspace
        if not (self.session/'created.json').exists():return None
        state={'phase':'ready','case_id':ri.CASE['case_id'],'source':ri.CASE['sources'][0]}
        if not w.exists():return dict(state,phase='failed',reason='已登记启动但未获得回执，停止自动重试。') if (self.session/'started.json').exists() else state
        try:
            if not (w/'pending.json').exists():return dict(state,phase='failed',reason='准备未完成。为避免重复模型调用，本任务停止，保留原证据。')
            if read(w/'intake.json')!=ri.CASE:raise ValueError('source changed')
            m=read(w/'model-result.json');report=ri.artifact(m);p=read(w/'pending.json')
            if m['model_mode']!='native_subscription_cli' or m['observed_tool_events']!=0 or p['expected']!=report:raise ValueError('contract mismatch')
            live=ri.core(w,'status',ri.PROJECT,ri.GOAL)
            key=p['tasks'][0]['action_hash']
            state.update(model=m,report=report,hash=key,core_status=live['status'])
            if live['expected']!=report or live['path']!='evidence.txt' or key!=live['tasks'][0]['action_hash']:raise ValueError('core mismatch')
            if live['status']=='awaiting_approval' and live['used']==0:
                if (self.session/'approved.json').exists():return dict(state,phase='failed',reason='审批请求已登记，但核心未确认；阻止重复审批。')
                return dict(state,phase='awaiting_approval')
            if live['status']=='succeeded' and live['used']==2:
                proof=ri.core(w,'verify',ri.PROJECT,ri.GOAL)
                path=w/'.agent-core'/('p-'+ri.PROJECT)/'evidence.txt';data=path.read_bytes()
                if data!=report.encode() or proof['sha256']!=hashlib.sha256(data).hexdigest() or proof['bytes']!=len(data):raise ValueError('readback mismatch')
                receipt=self.session/'approved.json'
                if not receipt.exists() or read(receipt)['hash']!=key:raise ValueError('approval evidence missing')
                return dict(state,phase='PASS',proof=proof,events=ri.core(w,'events',ri.PROJECT,ri.GOAL),recovered=not (w/'final.json').exists())
            return dict(state,phase='failed',reason='核心未达到完整验收态。停止自动执行，保存证据。')
        except (ValueError,KeyError,TypeError,OSError,ri.n.Rejected,subprocess.TimeoutExpired):
            return dict(state,phase='failed',reason='独立文件/契约核验不通过；不可显示通过。')
    def status(self):
        state=self.state()
        return {'state':state,'revision':digest(state) if state else 'empty','task_id':self.workspace.name if state else None,'token':self.token}
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*_):pass
    def write(self,code,body,content='application/json'):
        if not isinstance(body,bytes):body=json.dumps(body,ensure_ascii=False).encode()
        self.send_response(code);self.send_header('Content-Type',content+'; charset=utf-8');self.send_header('Content-Length',str(len(body)))
        for k,v in {'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():self.send_header(k,v)
        self.end_headers()
        try:self.wfile.write(body)
        except BrokenPipeError:pass
    def host_ok(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
    def do_GET(self):
        if not self.host_ok():return self.write(400,{'error':'回环 Host 无效'})
        if self.path in ASSETS:
            f,t=ASSETS[self.path];return self.write(200,(HERE/f).read_bytes(),t)
        if self.path!='/api/status':return self.write(404,{'error':'未知资源'})
        with self.server.guard:return self.write(200,self.server.status())
    def do_POST(self):
        s=self.server
        if not self.host_ok() or self.headers.get('Origin')!=f'http://127.0.0.1:{s.server_port}' or self.headers.get('X-Workspace-Token')!=s.token:return self.write(403,{'error':'仅本机同源有效会话'})
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=2048 or self.headers.get('Content-Type')!='application/json':raise ValueError('invalid body')
            d=ri.n.strict_json(self.rfile.read(n).decode());action=self.path
            if action not in ('/api/create','/api/advance','/api/approve'):return self.write(404,{'error':'未知动作'})
            fields={'revision','event_id'}|({'role','hash'} if action=='/api/approve' else set())
            if not isinstance(d,dict) or set(d)!=fields or not all(type(v) is str for v in d.values()) or not re.fullmatch(r'[a-f0-9]{32}',d['event_id']):raise ValueError('bad fields')
            with s.guard:
                event=s.session/'events'/(d['event_id']+'.json')
                req={'action':action,'payload':d}
                if event.exists():
                    if read(event)!=req:raise ValueError('event conflict')
                    out=s.status();out['replay']=True;return self.write(200,out)
                before=s.status();state=before['state']
                if d['revision']!=before['revision']:return self.write(409,{'error':'状态变化，请刷新'})
                if action=='/api/create':
                    if state is not None:raise ValueError('already created')
                    store(event,req);store(s.session/'created.json',{'case':'public-r04','event':d['event_id']})
                elif action=='/api/advance':
                    if not state or state['phase']!='ready':raise ValueError('not ready')
                    # Durable intent, never rerun after an ambiguous restart.
                    if (s.session/'started.json').exists():raise ValueError('previous dispatch uncertain')
                    store(event,req);store(s.session/'started.json',{'event':d['event_id']})
                    call(s.workspace,'prepare','--enable-native')
                else:
                    if not state or state['phase']!='awaiting_approval' or d['role']!='real' or d['hash']!=state['hash']:raise ValueError('invalid approval')
                    if (s.session/'approved.json').exists():raise ValueError('approval already submitted')
                    store(event,req);store(s.session/'approved.json',{'event':d['event_id'],'hash':d['hash']})
                    call(s.workspace,'execute','--approval-hash',d['hash'])
                return self.write(200,s.status())
        except (ValueError,KeyError,TypeError,OSError,ri.n.Rejected,subprocess.TimeoutExpired):return self.write(400,{'error':'请求已被拒绝或结果不明；请刷新真实状态，不会自动重试。'})
    def do_PUT(self):self.write(405,{'error':'禁止'})
    do_DELETE=do_PATCH=do_PUT
if __name__=='__main__':
    os.umask(0o077);p=argparse.ArgumentParser();p.add_argument('port',type=int,nargs='?',default=8767);p.add_argument('session',nargs='?',default='default');a=p.parse_args()
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',a.session):p.error('session must be a simple local label')
    with Server(a.port,HERE/'runs'/a.session) as s:
        print(f'http://127.0.0.1:{s.server_port}/',flush=True);s.serve_forever()
