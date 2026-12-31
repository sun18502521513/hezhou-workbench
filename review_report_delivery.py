# coding: utf-8
"""Generate next-round bounded recommendation from sanitized QA booleans only."""
import hashlib,json,pathlib,os,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
EXPECTED={'empty_no_download','actual_managed_new_empty','actual_public_input_exact','preview_no_download','preview_no_model_intent','wrong_sha_no_model','missing_consent_no_model','actual_native_model_single_receipt','actual_json_semantic_classification','consent_timestamp_recorded','awaiting_approval_download_denied','actual_approved_PASS_and_SHA','actual_approval_time_recorded','download_explicit_not_automatic','missing_token_denied','wrong_report_sha_denied','wrong_revision_denied','arbitrary_file_path_denied','actual_browser_download_matches_SHA','tampered_report_download_denied','tampered_report_UI_disabled','restored_report_PASS','old_token_after_switch_denied','wrong_session_after_switch_denied','empty_other_session_no_report','reopened_actual_report_SAME','restart_retains_actual_PASS_and_proof','restart_browser_download_exact_same','no_overflow_360','no_overflow_390','one_native_model_file_and_event_unchanged'}
def build(checks):
 if type(checks) is not dict or set(checks)!=EXPECTED or any(type(x) is not bool for x in checks.values()):raise ValueError('only known sanitized result booleans')
 failures=sorted(k for k,v in checks.items() if not v)
 return {'schema_version':1,'review_id':'verified-report-delivery-004','source_type':'sanitized_independent_real_browser_checks',
 'summary_sha256':hashlib.sha256(json.dumps(checks,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
 'verified_count':sum(checks.values()),'total_count':len(checks),'failed_check_names':failures,
 'observed_issue':'V0.9 的实际已验真任务网页没有下载报告入口，固定报告端点返回404。',
 'impact':'用户必须复制文字或寻找本机内部账本才能取得已验真文件。',
 'acceptance':['only_one_explicit_model_call','unapproved_or_non_PASS_never_downloads','fixed_report_path_only','exact_current_session_token_revision_and_SHA','browser_download_bytes_match_proof','tamper_denied_and_restart_same_bytes'],
 'recommendation':('阻断发布，按失败检查修复且独立复测' if failures else '接纳固定报告下载候选；下一轮观察实际用户首次交付体验，仍不扩工具或任意文件访问。'),
 'candidate_gate':'NO_GO' if failures else 'GO_FOR_REVIEW_ONLY','automatic_apply':False,
 'required':['independent_regression','risk_review','explicit_approval_for_scope_change'],
 'forbidden':['read_raw_private_task_input','modify_core_automatically','expand_permissions','access_arbitrary_files','add_tools','incur_fees','resend_model_automatically'],
 'rollback':'回退下载展示与固定端点，不修改原报告、授权、账本或会话。'}
def main():
 source=ROOT/'report-delivery-checks.json';target=ROOT/'evolution-report-review.json'
 if source.is_symlink() or target.is_symlink() or source.stat().st_size>8192:raise ValueError('invalid summary')
 def unique(pairs):
  d={}
  for k,v in pairs:
   if k in d:raise ValueError('duplicate summary field')
   d[k]=v
  return d
 result=build(json.loads(source.read_text(),object_pairs_hook=unique));tmp=None
 try:
  with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',prefix='.report-review-',dir=ROOT,delete=False) as f:
   tmp=pathlib.Path(f.name);f.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n');f.flush();os.fsync(f.fileno())
  os.replace(tmp,target)
 finally:
  if tmp is not None and tmp.exists():tmp.unlink()
 print('REVIEW OUTPUT: '+result['candidate_gate'])
if __name__=='__main__':main()
