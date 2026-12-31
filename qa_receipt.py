# coding: utf-8
"""Offline local HTTP/receipt contract regression. Native provider never starts."""
import json, pathlib, tempfile, threading, unittest, uuid, urllib.request, urllib.error, datetime
import public_input_server as p
import receipt_view as r
SOURCE='https://docs.python.org/3.12/library/pathlib.html'
TEXT='The documented Path read_text method returns a decoded string representing the contents of the target file.'
def event_id():return uuid.uuid4().hex
class TestReceipts(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory(prefix='hezhou-receipt-');self.addCleanup(t.cleanup)
  self.session=pathlib.Path(t.name).resolve()/'session'
  self.orig_prepare=p.doc.prepare;self.invocations=0
  def abort(*args):
   self.invocations+=1
   raise p.ri.n.Rejected('synthetic_interruption_before_model')
  p.doc.prepare=abort;self.addCleanup(setattr,p.doc,'prepare',self.orig_prepare)
  self.start()
 def start(self):
  self.server=p.Server(0,self.session);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
  self.url=f'http://127.0.0.1:{self.server.server_port}';self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
 def stop(self):
  self.server.shutdown();self.server.server_close();self.server.lock.close();self.thread.join(3)
 def tearDown(self):self.stop()
 def status(self):
  return json.loads(self.opener.open(self.url+'/api/status',timeout=3).read())
 def post(self,action,d):
  old=self.status()
  req=urllib.request.Request(self.url+'/api/'+action,data=json.dumps(d).encode(),headers={'Content-Type':'application/json','Origin':self.url,'X-Workspace-Token':old['token']},method='POST')
  try:
   with self.opener.open(req,timeout=5) as response:return response.status,json.loads(response.read())
  except urllib.error.HTTPError as error:return error.code,json.loads(error.read())
 def preview(self):
  old=self.status();code,result=self.post('create',{'revision':old['revision'],'event_id':event_id(),'source_url':SOURCE,'text':TEXT})
  self.assertEqual(code,200);self.assertEqual(result['state']['phase'],'preview');return result
 def send(self,prev,digest=None,consent=None):
  data={'revision':prev['revision'],'event_id':event_id(),'input_hash':prev['state']['input_hash'] if digest is None else digest,'consent':p.doc.CONSENT if consent is None else consent}
  return data,self.post('advance',data)
 def test_preview_no_consent_no_model(self):
  d=self.preview()['state'];self.assertFalse(d['consent_receipt']['verified']);self.assertEqual(d['model_receipt']['confirmed_calls'],0);self.assertEqual(d['approval_receipt']['status'],'not_available');self.assertEqual(self.invocations,0);self.assertFalse((self.session/'started.json').exists())
 def test_wrong_sha_and_missing_consent_never_dispatch(self):
  s=self.preview()
  for digest,consent in [('0'*64,None),(None,'')]:
   _,(code,_)=self.send(s,digest,consent);self.assertEqual(code,400)
  self.assertEqual(self.invocations,0);self.assertEqual(self.status()['state']['phase'],'preview');self.assertFalse((self.session/'started.json').exists())
 def test_actual_http_acceptance_time_uncertain_not_model(self):
  s=self.preview();_,(code,_)=self.send(s);self.assertEqual(code,400)
  d=self.status()['state'];self.assertEqual(d['phase'],'failed');self.assertTrue(d['consent_receipt']['verified']);self.assertEqual(d['consent_receipt']['time_basis'],'api_acceptance');self.assertEqual(d['consent_receipt']['input_hash'],s['state']['input_hash'])
  r.checked_time(d['consent_receipt']['accepted_utc']);self.assertIsNone(d['model_receipt']['confirmed_calls']);self.assertEqual(self.invocations,1)
 def test_restart_and_exact_replay_never_dispatch_again(self):
  s=self.preview();data,_=self.send(s);before=self.status()
  self.stop();self.start();after=self.status();self.assertEqual(before['state'],after['state']);self.assertNotEqual(before['token'],after['token'])
  code,response=self.post('advance',data);self.assertEqual(code,200);self.assertTrue(response['replay']);self.assertEqual(self.invocations,1)
 def test_tampered_marker_fails_closed(self):
  s=self.preview();self.send(s);f=self.session/'started.json';old=f.read_bytes();data=json.loads(old);data['input_hash']='0'*64;f.write_text(json.dumps(data))
  self.assertEqual(self.status()['state']['phase'],'failed');self.assertNotIn('consent_receipt',self.status()['state']);f.write_bytes(old);self.assertTrue(self.status()['state']['consent_receipt']['verified'])
 def test_tampered_time_fails_closed(self):
  self.send(self.preview());f=self.session/'started.json';old=f.read_bytes();d=json.loads(old);d['accepted_utc']='invalid';f.write_text(json.dumps(d))
  self.assertNotIn('consent_receipt',self.status()['state']);f.write_bytes(old);self.assertTrue(self.status()['state']['consent_receipt']['verified'])
 def test_missing_marker_with_event_blocks_retry(self):
  prev=self.preview();self.send(prev);f=self.session/'started.json';f.unlink()
  s=self.status();self.assertEqual(s['state']['phase'],'failed');self.assertNotIn('consent_receipt',s['state']);self.assertEqual(self.invocations,1)
 def test_tampered_input_and_recomputed_hash_still_fails(self):
  self.preview();f=self.server.workspace/'input.json';changed=p.doc.validated(SOURCE,TEXT+' More details.');f.write_text(json.dumps(changed))
  s=self.status();self.assertEqual(s['state']['phase'],'failed');self.assertNotIn('consent_receipt',s['state'])
 def test_forged_event_even_valid_input_sha_rejected(self):
  self.send(self.preview());marker=p.read(self.session/'started.json');f=self.session/'events'/(marker['event']+'.json');old=f.read_bytes();d=json.loads(old);d['payload']['consent']='other';f.write_text(json.dumps(d))
  self.assertNotIn('consent_receipt',self.status()['state']);f.write_bytes(old);self.assertTrue(self.status()['state']['consent_receipt']['verified'])
 def test_legacy_timestamp_is_not_claimed(self):
  self.send(self.preview());f=self.session/'started.json';d=p.read(f);d.pop('accepted_utc');f.write_text(json.dumps(d));state=self.status()['state'];self.assertIsNone(state['consent_receipt']['accepted_utc']);self.assertIn(state['consent_receipt']['time_basis'],('legacy_file_created','legacy_unrecorded'))
 def test_approval_marker_matches_event_and_input(self):
  s=self.preview()['state'];key='a'*64;event=event_id();p.store(self.session/'events'/(event+'.json'),{'action':'/api/approve','payload':{'event_id':event,'revision':'b'*64,'role':'real','hash':key}})
  p.store(self.session/'approved.json',{'event':event,'input_hash':s['input_hash'],'hash':key,'accepted_utc':r.now_utc()})
  self.assertTrue(r.approval(self.session,s,key)['verified'])
  with self.assertRaises(ValueError):r.approval(self.session,s,'c'*64)
 def test_symlink_and_duplicate_json_rejected(self):
  self.send(self.preview());f=self.session/'started.json';old=f.read_bytes();f.write_bytes(b'{"event":"one","event":"two"}')
  self.assertNotIn('consent_receipt',self.status()['state']);f.unlink();target=self.session/'copy';target.write_bytes(old);f.symlink_to(target)
  self.assertNotIn('consent_receipt',self.status()['state'])
if __name__=='__main__':unittest.main()
