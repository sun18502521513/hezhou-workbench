# coding: utf-8
"""Read and validate durable local consent/approval records; no external actions."""
import datetime, pathlib, re, os, stat
import server
import native_codex as n
def read(path):
 fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
 with os.fdopen(fd,"rb") as f:
  st=os.fstat(f.fileno())
  if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_size>4096:raise ValueError("invalid receipt file")
  raw=f.read(4097)
  if len(raw)>4096:raise ValueError("receipt too large")
 return n.strict_json(raw.decode("utf8","strict"))
HEX32=re.compile(r'[a-f0-9]{32}')
HEX64=re.compile(r'[a-f0-9]{64}')
def now_utc():
 return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def checked_time(value):
 if type(value) is not str or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z',value):raise ValueError('invalid UTC receipt time')
 dt=datetime.datetime.fromisoformat(value[:-1]+'+00:00')
 return dt
def event_records(session,action):
 result=[]
 directory=session/'events'
 if directory.is_symlink() or not directory.is_dir():raise ValueError('invalid event directory')
 for path in directory.glob('*.json'):
  if path.is_symlink() or not HEX32.fullmatch(path.stem):raise ValueError('invalid event file')
  v=read(path)
  if type(v) is not dict or set(v)!={'action','payload'} or type(v['payload']) is not dict:raise ValueError('event malformed')
  if v['action']==action:result.append((path.stem,v['payload']))
 return result
def one_event(session,action,expected):
 rows=event_records(session,action)
 if len(rows)!=1:raise ValueError('event count mismatch')
 event_id,payload=rows[0]
 if set(payload)!={'event_id','revision'}|set(expected) or payload['event_id']!=event_id or not HEX64.fullmatch(payload['revision']) and not (action=='/api/create' and payload['revision']=='empty') or any(payload[k]!=v for k,v in expected.items()):raise ValueError('event evidence mismatch')
 return event_id
def time_info(path,receipt):
 if 'accepted_utc' in receipt:
  dt=checked_time(receipt['accepted_utc'])
  # UTC recorded at API acceptance, close to durable file creation when supported.
  born=getattr(path.stat(),'st_birthtime',None)
  if born is not None and abs(dt.timestamp()-born)>5:raise ValueError('receipt chronology mismatch')
  return {'accepted_utc':receipt['accepted_utc'],'time_basis':'api_acceptance'}
 born=getattr(path.stat(),'st_birthtime',None)
 if born is not None:
  return {'accepted_utc':None,'record_created_utc':datetime.datetime.fromtimestamp(born,datetime.timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z'),'time_basis':'legacy_file_created'}
 return {'accepted_utc':None,'time_basis':'legacy_unrecorded'}
def validated_marker(session,filename,action,expected_marker,expected_event):
 p=session/filename
 if not p.is_file() or p.is_symlink():raise ValueError('receipt unavailable')
 receipt=read(p);keys={'event'}|set(expected_marker)
 if type(receipt) is not dict or set(receipt) not in (keys,keys|{'accepted_utc'}):raise ValueError('receipt schema mismatch')
 event_id=one_event(session,action,expected_event)
 if receipt['event']!=event_id or any(receipt[k]!=v for k,v in expected_marker.items()):raise ValueError('receipt evidence mismatch')
 return dict(verified=True,**expected_marker,**time_info(p,receipt))
def preview_check(session,d):
 one_event(session,'/api/create',{'source_url':d['source_url'],'text':d['text']})
def consent(session,d,consent_value):
 return validated_marker(session,'started.json','/api/advance',{'input_hash':d['input_hash'],'consent':consent_value},{'input_hash':d['input_hash'],'consent':consent_value})
def approval(session,d,key):
 return validated_marker(session,'approved.json','/api/approve',{'input_hash':d['input_hash'],'hash':key},{'role':'real','hash':key})
