# coding: utf-8
import json,unittest
import review_report_delivery as r
class Review(unittest.TestCase):
 def setUp(self):self.data=json.loads((r.ROOT/'report-delivery-checks.json').read_text())
 def test_actual_summary(self):
  o=r.build(self.data);self.assertEqual(o,json.loads((r.ROOT/'evolution-report-review.json').read_text()));self.assertEqual(o['verified_count'],31)
 def test_failure_no_go(self):
  o=r.build(dict(self.data,actual_browser_download_matches_SHA=False));self.assertEqual(o['candidate_gate'],'NO_GO')
 def test_extra_field_rejected(self):
  with self.assertRaises(ValueError):r.build(dict(self.data,private_text='synthetic negative'))
 def test_missing_or_nonbool(self):
  x=dict(self.data);x.pop('tampered_report_download_denied')
  for obj in (x,dict(self.data,missing_token_denied=1)):
   with self.assertRaises(ValueError):r.build(obj)
 def test_no_automatic_apply(self):
  o=r.build(self.data);self.assertFalse(o['automatic_apply']);self.assertIn('access_arbitrary_files',o['forbidden']);self.assertIn('resend_model_automatically',o['forbidden'])
if __name__=='__main__':unittest.main()
