# coding: utf-8
import copy,json,re
import evolution_view as v
r=v.load(v.P/'evolution-record.json');proofs=v.validated(r);proposal=v.next_record(r,proofs);markup=v.render(r,proofs)
checks={'four_sanitized_source_groups':len(proofs)==4,'explicit_gate_required':proposal['next_candidate']['automatic_apply'] is False and 'explicit_user_approval' in proposal['next_candidate']['required'],'offline_page_no_js_remote':all(x not in markup for x in ('<script','http://','https://','<iframe','<form')),'public_page_matches_disk':(v.P/'evolution.html').read_text()==markup,'public_machine_record_matches_disk':json.loads((v.P/'evolution-proposal.json').read_text())==proposal,'no_personal_paths_or_runtime':not re.search(r'/'+r'Users/[^/]+/|qa-[a-f0-9]{32}',json.dumps(proposal,ensure_ascii=False))}
for field,value in [('observed',{'first_browser_checks_passed':999}),('acceptance',{'actual_model_calls':99}),('sanitized_test_summaries',{'first_browser_checks_passed':{'failed':False}})]:
    x=copy.deepcopy(r);x[field].update(value)
    try:v.validated(x);checks['reject_false_'+field]=False
    except ValueError:checks['reject_false_'+field]=True
print(json.dumps(checks,indent=2));assert all(checks.values())
