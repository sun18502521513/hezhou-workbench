# coding: utf-8
import copy,json,unittest
import review_receipt as r
class Review(unittest.TestCase):
 def setUp(self):self.summary=json.loads((r.ROOT/'receipt-checks.json').read_text())
 def test_actual_summary_matches_output(self):
  result=r.build(self.summary)
  self.assertEqual(result,json.loads((r.ROOT/'evolution-receipt-review.json').read_text()))
  self.assertEqual(result['verified_count'],15);self.assertFalse(result['automatic_apply'])
 def test_failure_generates_no_go(self):
  changed=dict(self.summary,consent_checked_disabled_no_resend=False);result=r.build(changed)
  self.assertEqual(result['candidate_gate'],'NO_GO');self.assertIn('consent_checked_disabled_no_resend',result['failed_check_names'])
 def test_extra_private_field_rejected(self):
  with self.assertRaises(ValueError):r.build(dict(self.summary,private_text='synthetic negative fixture'))
 def test_non_boolean_rejected(self):
  with self.assertRaises(ValueError):r.build(dict(self.summary,legacy_real_PASS=1))
 def test_missing_check_rejected(self):
  changed=dict(self.summary);changed.pop('original_evidence_bytes_and_mtime_preserved')
  with self.assertRaises(ValueError):r.build(changed)
 def test_no_automatic_execution(self):
  result=r.build(self.summary)
  self.assertIn('resend_model_automatically',result['forbidden']);self.assertIn('expand_permissions',result['forbidden']);self.assertFalse(result['automatic_apply'])
if __name__=='__main__':unittest.main()
