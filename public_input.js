"use strict";
const $=id=>document.getElementById(id),el=(tag,text,cls)=>{let x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
let snapshot=null,busy=false;
function render(d){snapshot=d;let s=d.state,phase=s?.phase;$("workspace").textContent=d.task_id||"尚未创建";for(let name of ["source","text","create"])$(name).disabled=busy||!!s;
if(s?.source_url)$("source").value=s.source_url;if(s?.text)$("text").value=s.text;
$("send-check").disabled=busy||phase!=="preview";$("advance").disabled=busy||phase!=="preview"||!$("send-check").checked;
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
