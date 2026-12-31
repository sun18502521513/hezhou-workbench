"use strict";
const $=id=>document.getElementById(id),el=(tag,text,cls)=>{let x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
let snapshot=null,busy=false;
function receiptTime(r){if(r?.time_basis==="api_acceptance"&&r.accepted_utc)return "服务端接受时间（UTC）："+r.accepted_utc;if(r?.time_basis==="legacy_file_created"&&r.record_created_utc)return "旧版未保存明确点击时间；回执文件创建时间（UTC）："+r.record_created_utc;return "旧版未保存明确点击时间。";}
function receiptPanel(s){let box=el("div",undefined,"receipt-panel");box.append(el("h3","持久授权与验收回执"));
let c=s?.consent_receipt,m=s?.model_receipt,a=s?.approval_receipt;
if(c?.verified&&c.status==="accepted"){box.append(el("b","✓ 已明确同意（持久回执已核）","ok"),el("p",receiptTime(c)),el("p","输入 SHA-256"),el("code",c.input_hash));}
else box.append(el("b",s?.phase==="failed"?"同意回执未能确认":"尚未明确同意","warn"),el("p","仅勾选并提交才登记同意；刷新不会自动发送。"));
if(m?.status==="response_confirmed")box.append(el("b","✓ 模型调用：1 次已回执","ok"),el("p",m.elapsed_ms+"ms · 绑定同一输入 SHA"));else if(m?.status==="dispatch_unconfirmed")box.append(el("b","模型派发已登记，完整回执未确认","warn"));else box.append(el("b","模型调用：未确认或尚未分派","muted"));
if(a?.status==="verified")box.append(el("b","✓ 本地审批与产物已验真","ok"),el("p",receiptTime(a)),el("code",a.hash));else if(a?.status==="waiting")box.append(el("b","等待独立本地批准","warn"),el("code",a.hash));else if(a?.status==="submitted_unconfirmed")box.append(el("b","本地审批已登记，执行仍未确认","warn"));else box.append(el("p","本地审批：尚未就绪或不可确认。","muted"));
$("receipt").replaceChildren(box);}

function render(d){snapshot=d;let s=d.state,phase=s?.phase;$("workspace").textContent=d.task_id||"尚未创建";for(let name of ["source","text","create"])$(name).disabled=busy||!!s;
if(s?.source_url)$("source").value=s.source_url;if(s?.text)$("text").value=s.text;
$("send-check").checked=Boolean(s?.consent_receipt?.verified&&s.consent_receipt.status==="accepted");$("send-check").disabled=busy||phase!=="preview";$("advance").disabled=busy||phase!=="preview"||!$("send-check").checked;receiptPanel(s);
$("model").textContent=s?.model?(s.model.elapsed_ms/1000).toFixed(2)+"s":"—";$("count").textContent=phase==="PASS"?"2 / 2":"0 / 2";$("verified").textContent=phase==="PASS"?"PASS":"—";
for(let name of ["tasks","approval","result"])$(name).replaceChildren();$("events").textContent=JSON.stringify(s?.events||{},null,2);
let t=el("div",undefined,"card");t.append(el("h3","本地输入预览"),el("p",s?.source_url||"尚未创建"),el("p",s?.text||"用户输入尚未发送"),el("code",s?.input_hash||"输入哈希待生成"));$("tasks").append(t);
if(s?.reason)$("tasks").append(el("p",s.reason,"warn"));
if(phase==="awaiting_approval"){let b=el("div",undefined,"approval");b.append(el("b","完整动作哈希："),el("code",s.hash),el("pre",s.report));let c=el("input");c.type="checkbox";c.id="approval-check";let l=el("label"," 我核对并批准这一次本地写入");l.prepend(c);let btn=el("button","批准一次本地任务");btn.disabled=true;c.onchange=()=>btn.disabled=busy||!c.checked;btn.onclick=()=>act("approve",{role:"real",hash:s.hash});b.append(l,btn);$("approval").append(b)}
else $("approval").append(el("p","暂无待审批操作。","muted"));
if(s?.model){let q=el("div",undefined,"result-summary");q.append(el("b","真实模型回执"),el("p",s.model.elapsed_ms+"ms · 工具事件 "+s.model.observed_tool_events));$("result").append(q)}
if(phase==="PASS"){let q=el("div",undefined,"result-summary");q.append(el("strong","PASS"),el("p",s.proof.bytes+" bytes"),el("code",s.proof.sha256));$("result").append(q,el("pre",s.report))}
else $("result").append(el("p","报告将在验真后显示。","muted"));}
async function refresh(){if(busy)return;try{let r=await fetch("/api/status");if(!r.ok)throw Error("本地状态读取失败");render(await r.json());$("notice").textContent="状态已读取。"}catch(e){$("notice").textContent=e.message}}
async function act(endpoint,extra={}){if(busy||!snapshot)return;busy=true;let prev=snapshot;$("notice").textContent="正在执行，请勿重复操作…";render(prev);try{let event_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("");let r=await fetch("/api/"+endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-Workspace-Token":prev.token},body:JSON.stringify({revision:prev.revision,event_id,...extra})});let d=await r.json();if(!r.ok)throw Error(d.error);snapshot=d;$("notice").textContent="操作完成："+d.state.phase;}catch(e){$("notice").textContent=e.message;try{let r=await fetch("/api/status");if(r.ok)snapshot=await r.json()}catch(_){}}finally{busy=false;render(snapshot)}}
$("create").onclick=()=>act("create",{source_url:$("source").value,text:$("text").value});$("send-check").onchange=()=>{$("advance").disabled=busy||snapshot?.state?.phase!=="preview"||!$("send-check").checked};$("advance").onclick=()=>{if($("send-check").checked)act("advance",{input_hash:snapshot.state.input_hash,consent:"public-text-only-one-subscription-call"})};$("refresh").onclick=refresh;refresh();
