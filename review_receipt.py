# coding: utf-8
"""Deterministic next-round suggestion from sanitized independent QA booleans.
Read fixed summary only, never task content, event IDs, model logs, credentials or permission settings.
"""
import hashlib,json,pathlib,os,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
EXPECTED={'legacy_real_PASS','explicit_legacy_consent_and_not_fabricated_time','legacy_input_sha_visible','real_confirmed_single_model_and_approval','consent_checked_disabled_no_resend','refresh_preserves_receipt','restart_actual_state_exact','no_overflow_360','no_overflow_390','preview_unsent','preview_checkbox_not_automatically_selected','explicit_checkbox_enables_send_only','unsent_checkbox_cleared_on_refresh','no_native_intent_or_response','original_evidence_bytes_and_mtime_preserved'}
def build(checks):
 if type(checks) is not dict or set(checks)!=EXPECTED or any(type(x) is not bool for x in checks.values()):raise ValueError('only known sanitized result booleans accepted')
 failures=sorted(k for k,v in checks.items() if not v)
 return {'schema_version':1,'review_id':'receipt-visibility-002','source_type':'sanitized_independent_browser_check_summary',
 'summary_sha256':hashlib.sha256(json.dumps(checks,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
 'verified_count':sum(checks.values()),'total_count':len(checks),'failed_check_names':failures,
 'observed_issue':'V0.8刷新后禁用的同意框未清楚显示此前的持久授权。',
 'recommendation':('修复失败检查，重新独立验收；暂不发布' if failures else '接纳回执显示候选；下一步测试新会话创建体验，保留已有任务与二次授权。'),
 'candidate_gate':'NO_GO' if failures else 'GO_FOR_REVIEW_ONLY','automatic_apply':False,
 'required':['independent_regression','risk_review','explicit_approval_for_scope_change'],
 'forbidden':['read_raw_task_input','modify_core_automatically','expand_permissions','add_tools','incur_fees','resend_model_automatically'],
 'rollback':'只回退展示及回执校验候选；不迁移、删除或重播已有账本。'}
def main():
 path=ROOT/'receipt-checks.json'
 if path.is_symlink() or path.stat().st_size>4096:raise ValueError('invalid summary')
 def unique(pairs):
  result={}
  for k,v in pairs:
   if k in result:raise ValueError('duplicate summary key')
   result[k]=v
  return result
 summary=json.loads(path.read_text(),object_pairs_hook=unique)
 result=build(summary)
 target=ROOT/'evolution-receipt-review.json'
 if target.is_symlink():raise ValueError('review output symlink rejected')
 tmp=None
 try:
  with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',prefix='.receipt-review-',dir=ROOT,delete=False) as f:
   tmp=pathlib.Path(f.name)
   f.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n');f.flush();os.fsync(f.fileno())
  os.replace(tmp,target)
 finally:
  if tmp is not None and tmp.exists():tmp.unlink()
 print('REVIEW OUTPUT: '+result['candidate_gate'])
if __name__=='__main__':main()
