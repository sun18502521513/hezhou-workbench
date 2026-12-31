# coding: utf-8
"""Private local session registry; only generated labels, atomic pointer, no model dispatch."""
import fcntl,json,os,pathlib,re,secrets,stat,tempfile
LABEL=re.compile(r'(?:public-doc|doc-user-[a-f0-9]{32})')
EVENT=re.compile(r'[a-f0-9]{32}')
MAX_SESSIONS=64
MAX_OPERATIONS=512
def valid_label(v):return type(v) is str and LABEL.fullmatch(v) is not None
def strict(raw):
 def unique(items):
  result={}
  for k,v in items:
   if k in result:raise ValueError('duplicate registry field')
   result[k]=v
  return result
 return json.loads(raw,object_pairs_hook=unique)
def private_dir(p):
 st=p.lstat()
 if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700 or p.resolve()!=p:raise ValueError('invalid private directory')
def lock_file(p):
 fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
 f=os.fdopen(fd,'a')
 try:
  st=os.fstat(f.fileno())
  if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600:raise ValueError('invalid lock')
  fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);return f
 except BaseException:f.close();raise
class Registry:
 def __init__(self,root):
  self.root=root;root.mkdir(mode=0o700,parents=True,exist_ok=True);private_dir(root)
  self.lock=lock_file(root/'.doc-sessions.lock');self.path=root/'doc-sessions.json'
  try:
   if not self.path.exists():
    session=root/'public-doc';session.mkdir(mode=0o700,exist_ok=True);private_dir(session)
    self._write({'version':1,'current':'public-doc','sessions':['public-doc'],'operations':{}})
   self.data=self.read()
  except BaseException:self.lock.close();raise
 def valid(self,d):
  if type(d) is not dict or set(d)!={'version','current','sessions','operations'} or type(d['version']) is not int or d['version']!=1:raise ValueError('invalid registry')
  labels=d['sessions']
  if type(labels) is not list or not 1<=len(labels)<=MAX_SESSIONS or any(not valid_label(x) for x in labels) or len(set(labels))!=len(labels) or 'public-doc' not in labels or d['current'] not in labels:raise ValueError('invalid session labels')
  ops=d['operations']
  if type(ops) is not dict or len(ops)>MAX_OPERATIONS or any(type(k) is not str or not EVENT.fullmatch(k) or type(v) is not dict or set(v)!={'action','target'} or v['action'] not in ('new','open') or v['target'] not in labels for k,v in ops.items()):raise ValueError('invalid registry operation')
  for label in labels:private_dir(self.root/label)
  return d
 def read(self):
  fd=os.open(self.path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
  with os.fdopen(fd,'rb') as f:
   st=os.fstat(f.fileno())
   if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600 or st.st_size>65536:raise ValueError('invalid registry file')
   raw=f.read(65537)
   if len(raw)>65536:raise ValueError('large registry')
  return self.valid(strict(raw.decode('utf8','strict')))
 def _write(self,d):
  self.valid(d)
  tmp=None
  try:
   with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',prefix='.doc-registry-',dir=self.root,delete=False) as f:
    tmp=pathlib.Path(f.name);f.write(json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\n');f.flush();os.fsync(f.fileno())
   if self.path.is_symlink():raise ValueError('registry symlink')
   os.replace(tmp,self.path)
  finally:
   if tmp is not None and tmp.exists():tmp.unlink()
 def stage(self,event,action,target=None):
  current=self.read()
  if current!=self.data:raise ValueError('registry changed externally')
  if type(event) is not str or not EVENT.fullmatch(event) or event in current['operations'] or len(current['operations'])>=MAX_OPERATIONS:raise ValueError('invalid or duplicate session operation')
  labels=list(current['sessions'])
  if action=='new':
   if len(labels)>=MAX_SESSIONS:raise ValueError('session limit reached')
   target='doc-user-'+secrets.token_hex(16)
   (self.root/target).mkdir(mode=0o700,exist_ok=False);labels.append(target)
  elif action=='open':
   if not valid_label(target) or target not in labels or target==current['current']:raise ValueError('not a selectable session')
  else:raise ValueError('unknown session action')
  private_dir(self.root/target)
  lock=lock_file(self.root/target/'server.lock')
  try:
   (self.root/target/'events').mkdir(mode=0o700,exist_ok=True);private_dir(self.root/target/'events')
   ops=dict(current['operations']);ops[event]={'action':action,'target':target}
   updated={'version':1,'current':target,'sessions':labels,'operations':ops}
   self._write(updated);self.data=updated
   return target,lock
  except BaseException:lock.close();raise
 def close(self):
  if not self.lock.closed:self.lock.close()
