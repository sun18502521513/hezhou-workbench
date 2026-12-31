# coding: utf-8
"""Generate a bounded session UX next-round suggestion from sanitized boolean evidence."""
import hashlib,json,pathlib,os,tempfile
ROOT=pathlib.Path(__file__).resolve().parent
EXPECTED={'managed_GUI_initial_empty','new_needs_explicit_confirmation','old_real_preview_created','unfinished_consent_checkbox_selected','new_actual_UI_session_empty','new_no_old_draft_or_consent','new_token_rotated','second_independent_preview','old_preview_reopened_exact','old_unsent_consent_not_restored','old_local_content_bytes_mtime_preserved','second_reopened_exact','restart_restores_current_and_all_sessions','restart_rotates_token','old_original_preserved_after_restart','no_overflow_360','no_overflow_390','no_model_or_approval_dispatch_any_session'}
def build(checks):
 if type(checks) is not dict or set(checks)!=EXPECTED or any(type(x) is not bool for x in checks.values()):raise ValueError('only known sanitized booleans')
 failures=sorted(k for k,v in checks.items() if not v)
 return {'schema_version':1,'review_id':'local-session-ux-003','source_type':'sanitized_independent_real_browser_no_model_checks',
 'summary_sha256':hashlib.sha256(json.dumps(checks,sort_keys=True,separators=(',',':')).encode()).hexdigest(),
 'verified_count':sum(checks.values()),'total_count':len(checks),'failed_check_names':failures,
 'observed_issue':'V0.8.1完成单会话后没有网页新建入口，下一任务需终端指定会话标签。',
 'recommendation':('阻断发布，按失败检查修复后独立复测' if failures else '接纳受限新建与恢复候选；下一轮先研究长会话列表可读性和保全旧任务，禁止自动扩大能力。'),
 'candidate_gate':'NO_GO' if failures else 'GO_FOR_REVIEW_ONLY','automatic_apply':False,
 'required':['independent_regression','risk_review','explicit_approval_for_scope_change'],
 'forbidden':['read_raw_task_input','modify_core_automatically','expand_permissions','add_tools','incur_fees','resend_model_automatically','delete_old_tasks'],
 'rollback':'回退管理入口，保留每个独立工作目录；原旧命令显式选择生成会话可用，不重放模型。'}
def main():
 source=ROOT/'session-checks.json';target=ROOT/'evolution-session-review.json'
 if source.is_symlink() or target.is_symlink() or source.stat().st_size>4096:raise ValueError('invalid review path')
 def unique(pairs):
  out={}
  for k,v in pairs:
   if k in out:raise ValueError('duplicate summary key')
   out[k]=v
  return out
 result=build(json.loads(source.read_text(),object_pairs_hook=unique));tmp=None
 try:
  with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',prefix='.session-review-',dir=ROOT,delete=False) as f:
   tmp=pathlib.Path(f.name);f.write(json.dumps(result,ensure_ascii=False,indent=2)+'\n');f.flush();os.fsync(f.fileno())
  os.replace(tmp,target)
 finally:
  if tmp is not None and tmp.exists():tmp.unlink()
 print('REVIEW OUTPUT: '+result['candidate_gate'])
if __name__=='__main__':main()
