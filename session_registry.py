# coding: utf-8
"""Private local session registry; only generated labels, atomic pointer, no model dispatch."""
import fcntl,json,os,pathlib,re,secrets,stat,tempfile
LABEL=re.compile(r'(?:public-doc|doc-user-[a-f0-9]{32})')
EVENT=re.compile(r'[a-f0-9]{32}')
MAX_SESSIONS=64
MAX_OPERATIONS=512
MAX_REGISTRY_BYTES=65536
class CapacityError(ValueError):
 def __init__(self,code):self.code=code;super().__init__(code)
CAPACITY_MESSAGES={
 'session_limit':'已达到受管会话上限（64）；不能新建会话。仍可在剩余管理容量内切换现有会话。',
 'operation_limit':'已达到受管会话管理操作上限（512）；不能新建或切换会话。当前任务仍可查看。',
 'byte_limit':'本机受管会话登记记录字节容量不足（65536）；该操作无法安全保存。当前任务保持不变。'}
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
   if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o600 or st.st_size>MAX_REGISTRY_BYTES:raise ValueError('invalid registry file')
   raw=f.read(MAX_REGISTRY_BYTES+1)
   if len(raw)>MAX_REGISTRY_BYTES:raise ValueError('large registry')
  d=self.valid(strict(raw.decode('utf8','strict')));self._read_size=len(raw);return d
 @staticmethod
 def _encode(d):
  # Same canonical UTF-8 bytes for preflight and final atomic write.
  return (json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode('utf8')
 def _bounded_bytes(self,d):
  raw=self._encode(d)
  if len(raw)>MAX_REGISTRY_BYTES:raise CapacityError('byte_limit')
  return raw
 def _write(self,d):
  self.valid(d);raw=self._bounded_bytes(d)
  tmp=None
  try:
   with tempfile.NamedTemporaryFile(mode='wb',prefix='.doc-registry-',dir=self.root,delete=False) as f:
    tmp=pathlib.Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
   if self.path.is_symlink():raise ValueError('registry symlink')
   os.replace(tmp,self.path)
  finally:
   if tmp is not None and tmp.exists():tmp.unlink()
 @staticmethod
 def _candidate(current,event,action,target):
  labels=list(current['sessions'])
  if action=='new':labels.append(target)
  ops=dict(current['operations']);ops[event]={'action':action,'target':target}
  return {'version':1,'current':target,'sessions':labels,'operations':ops}
 def capacity(self):
  current=self.data;labels=current['sessions'];ops=current['operations']
  result={'sessions_used':len(labels),'sessions_max':MAX_SESSIONS,'operations_used':len(ops),'operations_max':MAX_OPERATIONS,
          'bytes_used':self._read_size,'bytes_max':MAX_REGISTRY_BYTES,'new_available':False,'new_block_reason':None,'open_available':[]}
  if len(ops)>=MAX_OPERATIONS:
   result['new_block_reason']='operation_limit';return result
  # All valid event IDs have exactly 32 ASCII hex bytes; choose a never-used
  # placeholder solely to measure the identical serialized candidate size.
  event=next(f'{i:032x}' for i in range(len(ops)+1) if f'{i:032x}' not in ops)
  if len(labels)>=MAX_SESSIONS:result['new_block_reason']='session_limit'
  else:
   target=next('doc-user-'+f'{i:032x}' for i in range(len(labels)+1) if 'doc-user-'+f'{i:032x}' not in labels)
   if len(self._encode(self._candidate(current,event,'new',target)))<=MAX_REGISTRY_BYTES:result['new_available']=True
   else:result['new_block_reason']='byte_limit'
  # Targets are strictly ASCII labels of one of two lengths, no JSON escapes;
  # same length => same exact candidate byte count, including current pointer.
  sizes={}
  for target in labels:
   if target==current['current']:continue
   key=len(target)
   if key not in sizes:sizes[key]=len(self._encode(self._candidate(current,event,'open',target)))
   if sizes[key]<=MAX_REGISTRY_BYTES:result['open_available'].append(target)
  return result
 def stage(self,event,action,target=None):
  current=self.read()
  if current!=self.data:raise ValueError('registry changed externally')
  if type(event) is not str or not EVENT.fullmatch(event) or event in current['operations']:raise ValueError('invalid or duplicate session operation')
  if len(current['operations'])>=MAX_OPERATIONS:raise CapacityError('operation_limit')
  labels=current['sessions']
  if action=='new':
   if len(labels)>=MAX_SESSIONS:raise CapacityError('session_limit')
   target='doc-user-'+secrets.token_hex(16)
   if target in labels:raise ValueError('duplicate generated session')
  elif action=='open':
   if not valid_label(target) or target not in labels or target==current['current']:raise ValueError('not a selectable session')
  else:raise ValueError('unknown session action')
  updated=self._candidate(current,event,action,target)
  # Commit and preflight are within the original exclusive Registry lock and
  # managed server guard. Reject before any new directory, lock or event write.
  self._bounded_bytes(updated)
  if action=='new':(self.root/target).mkdir(mode=0o700,exist_ok=False)
  private_dir(self.root/target)
  lock=lock_file(self.root/target/'server.lock')
  try:
   (self.root/target/'events').mkdir(mode=0o700,exist_ok=True);private_dir(self.root/target/'events')
   self._write(updated);self.data=updated
   return target,lock
  except BaseException:lock.close();raise
 def close(self):
  if not self.lock.closed:self.lock.close()
