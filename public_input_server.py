# coding: utf-8
"""Independent public documentation workbench using the existing local approval core."""
import argparse,fcntl,hashlib,http.server,json,os,pathlib,re,secrets,subprocess,sys,threading
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'core/v0.6'))
import public_doc as doc
import real_intake as ri
from server import Handler as OldHandler,digest,store,read
import receipt_view as rv
import session_registry as sr
import report_delivery as delivery
ASSETS={'/':('public_input.html','text/html'),'/app.js':('public_input.js','text/javascript'),'/style.css':('public_input.css','text/css')}
def provider_file_available():
 # Local file predicate only: not an authentication, quota, or service probe.
 # ask() retains the same check again at the actual dispatch boundary.
 try:return pathlib.Path(doc.n.CLI).is_file() and os.access(doc.n.CLI,os.X_OK)
 except OSError:return False
class Server(http.server.ThreadingHTTPServer):
 daemon_threads=True;allow_reuse_address=True
 def __init__(self,port,session):
  self.token=secrets.token_hex(32);self.guard=threading.Lock();self.session=session;self.workspace=session/'nucleus-real-run-public-input'
  session.mkdir(mode=0o700,parents=True,exist_ok=True)
  if session.is_symlink() or session.resolve()!=session:raise ValueError('invalid session')
  self.lock=sr.lock_file(session/'server.lock')
  (session/'events').mkdir(mode=0o700,exist_ok=True);sr.private_dir(session/'events')
  super().__init__(('127.0.0.1',port),Handler)
 def state(self):
  w=self.workspace
  if not w.exists():return None
  try:
   d=doc.validate_record(doc.load(w/'input.json'));rv.preview_check(self.session,d)
   s=dict(d,phase='preview',consent_receipt={'verified':False,'status':'not_consented'},model_receipt={'status':'not_dispatched','confirmed_calls':0},approval_receipt={'status':'not_available'})
   if not (self.session/'started.json').exists():
    if rv.event_records(self.session,'/api/advance'):raise ValueError('unconfirmed send intent')
    return s
   s['consent_receipt']=dict(rv.consent(self.session,d,doc.CONSENT),status='accepted')
   s['model_receipt']={'status':'dispatch_unconfirmed','confirmed_calls':None}

   if not (w/'pending.json').exists():return dict(s,phase='failed',reason='模型派发未取得完整回执；停止自动重试。')
   m=doc.load(w/'model-result.json');report=doc.report(d,m);p=doc.load(w/'pending.json')
   if m['model_mode']!='native_subscription_cli' or m['observed_tool_events']!=0 or p['expected']!=report:raise ValueError('contract mismatch')
   live=ri.core(w,'status',doc.PROJECT,doc.GOAL);key=p['tasks'][0]['action_hash']
   s.update(model=m,report=report,hash=key,core_status=live['status'],model_receipt={'status':'response_confirmed','confirmed_calls':1,'elapsed_ms':m['elapsed_ms'],'input_hash':d['input_hash']})
   if live['expected']!=report or live['path']!='evidence.txt' or key!=live['tasks'][0]['action_hash']:raise ValueError('core mismatch')
   if live['status']=='awaiting_approval' and live['used']==0:
    if (self.session/'approved.json').exists():
     s['approval_receipt']=dict(rv.approval(self.session,d,key),status='submitted_unconfirmed')
     return dict(s,phase='failed',reason='审批已提交但未获确认。')
    if rv.event_records(self.session,'/api/approve'):raise ValueError('unconfirmed approval intent')
    s['approval_receipt']={'status':'waiting','hash':key}
    return dict(s,phase='awaiting_approval')
   if live['status']=='succeeded' and live['used']==2:
    proof=ri.core(w,'verify',doc.PROJECT,doc.GOAL)
    data=(w/'.agent-core'/('p-'+doc.PROJECT)/'evidence.txt').read_bytes()
    if data!=report.encode() or proof['sha256']!=hashlib.sha256(data).hexdigest() or proof['bytes']!=len(data):raise ValueError('readback mismatch')
    s['approval_receipt']=dict(rv.approval(self.session,d,key),status='verified')
    return dict(s,phase='PASS',proof=proof,events=ri.core(w,'events',doc.PROJECT,doc.GOAL))
   return dict(s,phase='failed',reason='本地执行状态未达到验收条件。')
  except (ValueError,KeyError,TypeError,OSError,ri.n.Rejected,subprocess.TimeoutExpired):
   return {'phase':'failed','reason':'输入、批准或产物契约不能验证。不会继续执行。'}
 def status(self):
  s=self.state();return {'state':s,'revision':digest(s) if s else 'empty','task_id':self.workspace.name if s else None,'token':self.token,'provider_file_available':provider_file_available()}
class ManagedServer(Server):
 def __init__(self,port,root):
  self.registry=sr.Registry(root)
  try:super().__init__(port,root/self.registry.data['current'])
  except BaseException:self.registry.close();raise
 def status(self):
  label=self.session.name
  try:
   if self.registry.read()!=self.registry.data:raise ValueError('registry changed')
   s=self.state();capacity=self.registry.capacity();ok=True
  except (ValueError,KeyError,TypeError,OSError,UnicodeError):
   s={'phase':'failed','reason':'会话目录无法验真，停止新建、切换和模型调用。'};capacity=None;ok=False
  return {'state':s,'revision':digest({'session':label,'state':s}),'task_id':self.workspace.name if s else None,'token':self.token,'provider_file_available':provider_file_available(),'managed':True,'registry_ok':ok,'capacity':capacity,'session_id':label,'sessions':self.registry.data['sessions']}
 def switch(self,event,action,target=None):
  label,lock=self.registry.stage(event,action,target)
  old=self.lock;self.lock=lock;self.session=self.registry.root/label;self.workspace=self.session/'nucleus-real-run-public-input';self.token=secrets.token_hex(32)
  old.close()
 def server_close(self):
  try:super().server_close()
  finally:
   if hasattr(self,'lock') and not self.lock.closed:self.lock.close()
   self.registry.close()
class Handler(OldHandler):
 def do_GET(self):
  if not self.host_ok():return self.write(400,{'error':'仅回环Host'})
  if self.path in ASSETS:
   f,t=ASSETS[self.path];return self.write(200,(HERE/f).read_bytes(),t)
  if self.path=='/api/report-download':return self.report_download()
  if self.path!='/api/status':return self.write(404,{'error':'未知资源'})
  with self.server.guard:return self.write(200,self.server.status())
 def report_download(self):
  s=self.server
  if self.headers.get('X-Workspace-Token')!=s.token:return self.write(403,{'error':'本机会话令牌无效'})
  try:
   with s.guard:
    if self.headers.get('X-Workspace-Token')!=s.token:return self.write(403,{'error':'会话已变化'})
    if isinstance(s,ManagedServer) and self.headers.get('X-Session-ID')!=s.session.name:return self.write(409,{'error':'报告会话不匹配'})
    current=s.status();state=current['state']
    if self.headers.get('X-Revision')!=current['revision'] or not state or state['phase']!='PASS' or self.headers.get('X-Report-SHA256')!=state['proof']['sha256']:return self.write(409,{'error':'报告尚未通过验真或已变化；请刷新状态'})
    data=delivery.read_verified(s.workspace,doc.PROJECT,state['proof'])
    if data!=state['report'].encode():raise ValueError('contract mismatch')
    self.send_response(200)
    self.send_header('Content-Type','text/plain; charset=utf-8')
    self.send_header('Content-Disposition','attachment; filename="hezhou-report.txt"')
    self.send_header('Content-Length',str(len(data)))
    self.send_header('Cache-Control','no-store')
    self.send_header('X-Content-Type-Options','nosniff')
    self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'")
    self.end_headers()
    try:self.wfile.write(data)
    except BrokenPipeError:pass
  except (TypeError,ValueError,KeyError,OSError,UnicodeError,ri.n.Rejected,subprocess.TimeoutExpired):return self.write(409,{'error':'报告证据无法再次验真；没有交付任何文件'})
 def do_POST(self):
  s=self.server
  if not self.host_ok() or self.headers.get('Origin')!=f'http://127.0.0.1:{s.server_port}' or self.headers.get('X-Workspace-Token')!=s.token:return self.write(403,{'error':'仅本机同源有效会话'})
  try:
   size=int(self.headers.get('Content-Length','0'))
   if not 0<size<=3000 or self.headers.get('Content-Type')!='application/json':raise ValueError('bad body')
   d=ri.n.strict_json(self.rfile.read(size).decode());action=self.path
   fields={'/api/create':{'source_url','text'},'/api/advance':{'input_hash','consent'},'/api/approve':{'role','hash'}}
   managed=isinstance(s,ManagedServer)
   if managed:fields.update({'/api/new-session':set(),'/api/open-session':{'target'}})
   if action not in fields:return self.write(404,{'error':'未知动作'})
   if type(d) is not dict or set(d)!={'revision','event_id'}|fields[action] or any(type(v) is not str for v in d.values()) or not re.fullmatch(r'[a-f0-9]{32}',d['event_id']):raise ValueError('bad fields')
   with s.guard:
    if self.headers.get('X-Workspace-Token')!=s.token:return self.write(403,{'error':'会话已切换，请刷新'})
    if managed and self.headers.get('X-Session-ID')!=s.session.name:return self.write(409,{'error':'会话编号不匹配，请刷新'})
    if action in ('/api/new-session','/api/open-session'):
     if d['revision']!=s.status()['revision']:return self.write(409,{'error':'会话状态已改变'})
     try:s.switch(d['event_id'],'new' if action=='/api/new-session' else 'open',d.get('target'))
     except sr.CapacityError as e:return self.write(400,{'error':sr.CAPACITY_MESSAGES[e.code],'capacity_error':e.code})
     return self.write(200,s.status())
    event=s.session/'events'/(d['event_id']+'.json');req={'action':action,'payload':d}
    if event.exists():
     if read(event)!=req:raise ValueError('event conflict')
     out=s.status();out['replay']=True;return self.write(200,out)
    before=s.status();state=before['state']
    if d['revision']!=before['revision']:return self.write(409,{'error':'状态已改变'})
    if action=='/api/create':
     if state is not None:raise ValueError('already created')
     # This typed rejection is emitted only before the durable create event,
     # workspace, model and approval writes. Other failures stay uncertain.
     try:value=doc.validated(d['source_url'],d['text'])
     except ri.n.Rejected:
      return self.write(400,{'error':'输入未通过服务端公开文本校验；未建立预览、未调用模型。请核对来源及公开摘要，不要输入私密资料。','create_error':'input_rejected_before_write'})
     store(event,req);s.workspace.mkdir(mode=0o700,exist_ok=False);store(s.workspace/'input.json',value)
    elif action=='/api/advance':
     if not state or state['phase']!='preview' or d['input_hash']!=state['input_hash'] or d['consent']!=doc.CONSENT or (s.session/'started.json').exists():raise ValueError('not ready or consent mismatch')
     # A known unavailable executable has not been dispatched. Block BEFORE
     # durable intent so the same preview can be used after an explicit refresh.
     # Once intent has been written the original no-auto-retry rule remains.
     if not provider_file_available():return self.write(409,{'error':'未找到可执行的官方 Codex CLI；未登记派发、未调用模型。修复本机安装后请刷新并重新明确同意。'})
     store(event,req);store(s.session/'started.json',{'event':d['event_id'],'input_hash':d['input_hash'],'consent':d['consent'],'accepted_utc':rv.now_utc()})
     doc.prepare(s.workspace,d['input_hash'],d['consent'])
    else:
     if not state or state['phase']!='awaiting_approval' or d['role']!='real' or d['hash']!=state['hash'] or (s.session/'approved.json').exists():raise ValueError('approval invalid')
     store(event,req);store(s.session/'approved.json',{'event':d['event_id'],'hash':d['hash'],'input_hash':state['input_hash'],'accepted_utc':rv.now_utc()})
     doc.execute(s.workspace,d['hash'])
    return self.write(200,s.status())
  except (TypeError,ValueError,KeyError,OSError,ri.n.Rejected,subprocess.TimeoutExpired):
   return self.write(400,{'error':'请求被拒绝。仅限白名单公开短文本，未知或可疑数据不发送；无法确认的操作不会重试。'})
if __name__=='__main__':
 os.umask(0o077);p=argparse.ArgumentParser();p.add_argument('port',type=int,nargs='?',default=8768);p.add_argument('session',nargs='?',default='public-doc');p.add_argument('--managed',action='store_true');a=p.parse_args()
 if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',a.session):p.error('invalid label')
 if a.managed and a.session!='public-doc':p.error('managed mode uses registry selection')
 with (ManagedServer(a.port,HERE/'runs') if a.managed else Server(a.port,HERE/'runs'/a.session)) as s:
  print(f'http://127.0.0.1:{s.server_port}/',flush=True);s.serve_forever()
