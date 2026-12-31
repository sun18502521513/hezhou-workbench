# coding: utf-8
import json,unittest
import review_sessions as r
class Review(unittest.TestCase):
 def setUp(self):self.data=json.loads((r.ROOT/'session-checks.json').read_text())
 def test_actual_summary(self):
  o=r.build(self.data);self.assertEqual(o,json.loads((r.ROOT/'evolution-session-review.json').read_text()));self.assertEqual(o['verified_count'],18)
 def test_failure_no_go(self):
  o=r.build(dict(self.data,no_model_or_approval_dispatch_any_session=False));self.assertEqual(o['candidate_gate'],'NO_GO')
 def test_extra_field_and_non_bool(self):
  for x in (dict(self.data,private_text='synthetic negative'),dict(self.data,new_needs_explicit_confirmation=1)):
   with self.assertRaises(ValueError):r.build(x)
 def test_missing_check(self):
  x=dict(self.data);x.pop('old_original_preserved_after_restart')
  with self.assertRaises(ValueError):r.build(x)
 def test_no_auto_apply(self):
  o=r.build(self.data);self.assertFalse(o['automatic_apply']);self.assertIn('delete_old_tasks',o['forbidden']);self.assertIn('resend_model_automatically',o['forbidden'])
if __name__=='__main__':unittest.main()
