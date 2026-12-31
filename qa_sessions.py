# coding: utf-8
"""Real localhost session registry regression; no model is ever invoked."""
import concurrent.futures,hashlib,json,pathlib,tempfile,threading,unittest,urllib.request,urllib.error,uuid,os
import public_input_server as p
import session_registry as sr
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
TEXT='The documented Path read_text method returns a decoded string representing the contents of the target file.'
TEXT2='The Path read_text method returns text and closes the file after reading its contents.'
def ev():return uuid.uuid4().hex
class Sessions(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory(prefix='hezhou-sessions-');self.addCleanup(t.cleanup);self.root=pathlib.Path(t.name).resolve()/'runs';self.start()
  original=p.doc.prepare
  def impossible(*args):self.fail('native model must not be invoked')
  p.doc.prepare=impossible;self.addCleanup(setattr,p.doc,'prepare',original)
 def start(self):
  self.s=p.ManagedServer(0,self.root);self.th=threading.Thread(target=self.s.serve_forever,daemon=True);self.th.start()
  self.url=f'http://127.0.0.1:{self.s.server_port}';self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 def stop(self):
  self.s.shutdown();self.s.server_close();self.th.join(3)
 def tearDown(self):self.stop()
 def get(self):
  return json.loads(self.opener.open(self.url+'/api/status',timeout=5).read())
 def post(self,action,old,extra=None,event=None,header_session=None,token=None):
  d={'revision':old['revision'],'event_id':event or ev(),**(extra or {})}
  req=urllib.request.Request(self.url+'/api/'+action,data=json.dumps(d).encode(),headers={'Content-Type':'application/json','Origin':self.url,'X-Workspace-Token':old['token'] if token is None else token,'X-Session-ID':old['session_id'] if header_session is None else header_session},method='POST')
  try:
   with self.opener.open(req,timeout=5) as response:return response.status,json.loads(response.read())
  except urllib.error.HTTPError as error:return error.code,json.loads(error.read())
 def create(self,text=TEXT):
  code,d=self.post('create',self.get(),{'source_url':SOURCE,'text':text});self.assertEqual(code,200);return d
 def new(self,event=None):
  code,d=self.post('new-session',self.get(),event=event);self.assertEqual(code,200);return d
 def open(self,target):
  code,d=self.post('open-session',self.get(),{'target':target});self.assertEqual(code,200);return d
 def test_initial_managed_empty(self):
  d=self.get();self.assertEqual(d['session_id'],'public-doc');self.assertIsNone(d['state']);self.assertTrue(d['managed']);self.assertEqual(d['sessions'],['public-doc'])
 def test_actual_preview_new_empty_old_retained(self):
  first=self.create();f=self.root/'public-doc/nucleus-real-run-public-input/input.json';old=(f.read_bytes(),f.stat().st_mtime_ns)
  second=self.new();self.assertNotEqual(first['session_id'],second['session_id']);self.assertNotEqual(first['token'],second['token']);self.assertIsNone(second['state'])
  self.assertEqual(len(second['sessions']),2)
  other=self.create(TEXT2);self.assertNotEqual(first['state']['input_hash'],other['state']['input_hash'])
  restored=self.open('public-doc');self.assertEqual(restored['state'],first['state']);self.assertEqual(old,(f.read_bytes(),f.stat().st_mtime_ns))
 def test_stale_token_rejected_after_switch(self):
  old=self.get();fresh=self.new();code,_=self.post('create',old,{'source_url':SOURCE,'text':TEXT});self.assertEqual(code,403);self.assertIsNone(self.get()['state'])
 def test_stale_session_header_even_fresh_token(self):
  old=self.get();fresh=self.new();code,_=self.post('create',fresh,{'source_url':SOURCE,'text':TEXT},header_session=old['session_id']);self.assertEqual(code,409);self.assertIsNone(self.get()['state'])
 def test_stale_revision_even_matching_current_token(self):
  old=self.get();new=self.new();fake=dict(new,revision=old['revision']);code,_=self.post('create',fake,{'source_url':SOURCE,'text':TEXT});self.assertEqual(code,409);self.assertIsNone(self.get()['state'])
 def test_registry_restart_restores_current_pointer(self):
  first=self.create();fresh=self.new();d=self.create(TEXT2);self.stop();self.start();recovered=self.get()
  self.assertEqual(recovered['session_id'],d['session_id']);self.assertEqual(recovered['state'],d['state']);self.assertNotEqual(recovered['token'],d['token']);self.assertEqual(self.open(first['session_id'])['state'],first['state'])
 def test_duplicate_management_id_rejected(self):
  event=ev();self.new(event)
  code,_=self.post('new-session',self.get(),event=event);self.assertEqual(code,400);self.assertEqual(len(self.get()['sessions']),2)
 def test_two_simultaneous_new_requests_only_one(self):
  old=self.get()
  with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
   futures=[pool.submit(self.post,'new-session',old) for _ in range(2)];codes=[f.result()[0] for f in futures]
  self.assertEqual(codes.count(200),1);self.assertTrue(any(x in (403,409) for x in codes));self.assertEqual(len(self.get()['sessions']),2)
 def test_unknown_path_rejected(self):
  for target in ('../../private','doc-user-'+'f'*32,'public-doc','/tmp'):
   code,_=self.post('open-session',self.get(),{'target':target});self.assertEqual(code,400)
 def test_other_managed_server_conflict(self):
  with self.assertRaises((ValueError,OSError)):p.ManagedServer(0,self.root)
 def test_other_session_lock_conflict_preserves_selection(self):
  first=self.create();second=self.new();other=p.Server(0,self.root/'public-doc')
  try:
   code,_=self.post('open-session',self.get(),{'target':'public-doc'});self.assertEqual(code,400);self.assertEqual(self.get()['session_id'],second['session_id'])
  finally:other.server_close();other.lock.close()
 def test_missing_consent_and_old_hash_in_new_session_rejected(self):
  first=self.create();self.new();now=self.create(TEXT2)
  for digest,consent in ((first['state']['input_hash'],p.doc.CONSENT),(now['state']['input_hash'],'')):
   code,_=self.post('advance',self.get(),{'input_hash':digest,'consent':consent});self.assertEqual(code,400)
  self.assertFalse(list(self.root.rglob('started.json')))
 def test_registry_tamper_fails_switch(self):
  f=self.root/'doc-sessions.json';raw=f.read_bytes();data=json.loads(raw);data['current']='../../private';f.write_text(json.dumps(data))
  try:
   code,_=self.post('new-session',self.get());self.assertEqual(code,400);self.assertEqual(self.get()['session_id'],'public-doc');self.assertFalse(self.get()['registry_ok']);self.assertEqual(self.get()['state']['phase'],'failed')
  finally:f.write_bytes(raw)
 def test_registry_limit_does_not_overwrite(self):
  old=sr.MAX_SESSIONS;sr.MAX_SESSIONS=2
  try:
   self.new();code,_=self.post('new-session',self.get());self.assertEqual(code,400);self.assertEqual(len(self.get()['sessions']),2)
  finally:sr.MAX_SESSIONS=old
 def test_committed_registry_pointer_survives_before_attach(self):
  old=self.get();self.stop()
  registry=sr.Registry(self.root)
  target,lock=registry.stage(ev(),'new')
  # Simulate shutdown after durable pointer write before any server attaches to the new task.
  lock.close();registry.close();self.start()
  d=self.get();self.assertEqual(d['session_id'],target);self.assertIsNone(d['state']);self.assertIn(old['session_id'],d['sessions'])
 def test_unregistered_orphan_directory_never_selectable(self):
  target='doc-user-'+'f'*32;(self.root/target).mkdir(mode=0o700)
  code,_=self.post('open-session',self.get(),{'target':target});self.assertEqual(code,400);self.assertNotIn(target,self.get()['sessions'])
 def test_no_model_files_or_intents_in_session_switching(self):
  self.create();self.new();self.create(TEXT2);self.open('public-doc')
  self.assertFalse(list(self.root.rglob('started.json')));self.assertFalse(list(self.root.rglob('model-result.json')));self.assertFalse(list(self.root.rglob('approved.json')))
if __name__=='__main__':unittest.main()
