# coding: utf-8
"""Render one checked, offline improvement record and machine-readable next-round proposal.
No model, no dispatch, no editing candidate code or permission.
"""
import hashlib,html,json,pathlib
P=pathlib.Path(__file__).resolve().parent
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def validated(record):
    required={'version','incident','observed','hypothesis','proposal','acceptance','decision','rollback','next','sanitized_test_summaries','verification_scope'}
    if set(record)!=required or record['version']!='public-review-1':raise ValueError('record contract')
    expected={'first_browser_checks_passed','resumed_browser_checks_passed','restart_bind_checks_passed','copy_inode_tamper_checks_passed'}
    groups=record['sanitized_test_summaries']
    if not isinstance(groups,dict) or set(groups)!=expected:raise ValueError('test group contract')
    proofs=[]
    for field,checks in groups.items():
        if not isinstance(checks,dict) or not checks or any(x is not True for x in checks.values()):raise ValueError('failed independent QA summary')
        count=len(checks)
        actual=record['observed'] if field=='first_browser_checks_passed' else record['acceptance']
        if type(actual[field]) is not int or actual[field]!=count:raise ValueError('claimed count mismatch')
        packed=json.dumps(checks,sort_keys=True,separators=(',',':')).encode()
        proofs.append({'metric':field,'count':count,'sha256':hashlib.sha256(packed).hexdigest(),'source':'evolution-record.json#sanitized_test_summaries'})
    if record['observed']['model_calls']!=1 or record['acceptance']['actual_model_calls']!=1 or record['acceptance']['actual_local_actions']!=2 or record['acceptance']['independent_readback']!='PASS':raise ValueError('inconsistent summary')
    return proofs
def render(record,proofs):
    esc=lambda s:html.escape(str(s),quote=True)
    timeline=[('01 · 真实故障',record['incident'],'记录一次实际失败，而非虚构样例'),('02 · 根因假设',record['hypothesis'],'缺少原端口 errno，不把假设说成确定根因'),('03 · 有限改进',record['proposal']['change'],'独占会话锁及全部原始安全门禁保持'),('04 · 独立验收',record['decision'],'只有满足验收证据才接纳候选'),('05 · 回退与下一轮',record['rollback'],record['next'])]
    cards=''.join(f'<article><h2>{esc(title)}</h2><p>{esc(desc)}</p><small>{esc(sub)}</small></article>' for title,desc,sub in timeline)
    rows=''.join(f'<tr><th>{esc(i["metric"])}</th><td>{i["count"]} / {i["count"]}</td><td><code>{esc(i["sha256"][:20])}…</code></td></tr>' for i in proofs)
    guards=''.join(f'<li>{esc(g)}</li>' for g in record['proposal']['unchanged'])
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>核舟 · 进化复盘 001</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#0f1823;color:#e7eef7;font:15px -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif}}header{{padding:24px 5%;background:#172333;border-bottom:1px solid #32455a;display:flex;justify-content:space-between;align-items:center}}header b{{font-size:23px}}.tag{{color:#78e2c9;font-size:13px}}main{{max-width:1150px;margin:auto;padding:32px 20px}}.hint{{color:#9eb5c9;line-height:1.6}}h1{{margin:6px 0;font-size:35px}}.stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:22px 0}}.stats div,article,.proof{{background:#19293a;border:1px solid #2d4259;border-radius:12px;padding:18px}}.stats strong{{display:block;color:#79e6c9;font-size:28px;margin-top:7px}}.stats small,article small{{color:#a2b9cb}}.grid{{display:grid;grid-template-columns:1.2fr 1fr;gap:14px}}article{{margin-bottom:12px}}h2{{font-size:17px;margin:0 0 8px}}p{{line-height:1.65;margin:6px 0 10px}}table{{border-collapse:collapse;width:100%;font-size:12px}}th,td{{text-align:left;padding:10px 5px;border-bottom:1px solid #30455d;overflow-wrap:anywhere}}th{{color:#aec0cf}}td:nth-child(2){{color:#78e2c9;white-space:nowrap}}ul{{line-height:1.8;padding-left:22px}}code{{font-size:10px;color:#a9d6d0}}a{{color:#78e2c9}}footer{{padding:18px;color:#94a9bd;text-align:center;font-size:12px}}@media(max-width:700px){{.grid{{display:block}}.stats strong{{font-size:22px}}.stats div{{padding:10px}}main{{padding:18px 10px}}header{{padding:14px}}h1{{font-size:26px}}}}
</style></head><body><header><b>核舟 / 经验与进化</b><span class="tag">真实验收记录 · 只读</span></header><main><div class="hint">进化记录 001 · 端口重启失败 → 恢复任务</div><h1>让每次失败变成下一轮的证据</h1><p class="hint">实际工程故障复盘及有限候选变更。自动修改核心、权限和工具均未开放。</p><div class="stats"><div><small>实际模型</small><strong>1 次</strong></div><div><small>真实本地动作</small><strong>2 / 2</strong></div><div><small>独立读回</small><strong>PASS</strong></div></div><div class="grid"><section>{cards}</section><section class="proof"><h2>证据检查</h2><p class="hint">从维护者脱敏 QA 布尔摘要重新核对计数及摘要 SHA；此公开导出不含原始本机账本和日志，不能据此重放真实模型。原核心42项测试此前通过。</p><table><thead><tr><th>检查组</th><th>通过</th><th>源摘要</th></tr></thead><tbody>{rows}</tbody></table><h2 style="margin-top:24px">不可自动越过的门禁</h2><ul>{guards}</ul><h2>下一轮建议</h2><p>只消费结构化候选建议，不自动执行变更；真实独立回归、风险审查和明确审批是必需条件。</p><p><a href="evolution-proposal.json">查看机器可读建议</a> · <a href="evolution-record.json">查看原始复盘</a></p></section></div></main><footer>本机离线导出 · 不访问网络 · 不修改核舟核心</footer></body></html>'''
def next_record(record,proofs):
    return {'schema_version':1,'record_id':'evolution-001','input_record_sha256':sha(P/'evolution-record.json'),'evidence':proofs,'finding':record['incident'],'hypothesis_unverified':record['hypothesis'],'accepted_candidate':record['proposal'],'outcome':record['acceptance'],'next_candidate':{'action':'structured_retro_export_and_review','automatic_apply':False,'required':['independent_regression','risk_review','explicit_user_approval'],'forbidden':['modify_core_automatically','expand_permissions','add_tools','incur_fees']},'rollback':record['rollback']}
def main():
    r=load(P/'evolution-record.json');proofs=validated(r)
    (P/'evolution-proposal.json').write_text(json.dumps(next_record(r,proofs),ensure_ascii=False,indent=2)+'\n')
    (P/'evolution.html').write_text(render(r,proofs))
    print('EXPORT PASS: '+str(len(proofs))+' validated sanitized summary groups; no core updates')
if __name__=='__main__':main()
