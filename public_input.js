"use strict";
const $=id=>document.getElementById(id),el=(tag,text,cls)=>{let x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
let snapshot=null,busy=false,displaySession=null,confirmed=false,requestSerial=0;
const STATUS_TIMEOUT_MS=10000;
const EXAMPLE_SOURCE="https://docs.python.org/3.12/library/json.html";
const EXAMPLE_TEXT="Python 标准库的 JSON 模块可以在 Python 对象和 JSON 文本之间转换数据。读取 JSON 文本后会得到相应的 Python 对象,也可以把常见的字典和列表转换成 JSON 文本。";
function updateExperience(){
 let phase=confirmed?snapshot?.state?.phase:null,step=phase==="PASS"?3:phase?2:1;
 for(let i=1;i<=3;i++){let node=$("step"+i);if(i===step)node.setAttribute("aria-current","step");else node.removeAttribute("aria-current");}
 $("stage-message").textContent=!confirmed?"当前状态未核实；请先刷新。":phase==="preview"?"预览已保存；到这里即可结束体验。若继续分析，请检查内容并明确同意。":phase==="awaiting_approval"?"模型建议已返回；核对完整报告与动作哈希，再独立决定是否批准本地写入。":phase==="PASS"?"任务已验真，请查看第三步的报告。":phase==="failed"?"任务未完成；请查看下方实际原因与回执。":"完成第一步后，预览会在这里显示。只想体验时，到预览为止即可。";
 let hasDraft=$("source").value!==""||$("text").value!=="";
 $("preview-helper").hidden=!(confirmed&&!busy&&snapshot?.state===null&&$("source").value===EXAMPLE_SOURCE&&$("text").value===EXAMPLE_TEXT);
 $("example").disabled=!confirmed||busy||snapshot?.state!==null||hasDraft;
 $("example-hint").textContent=hasDraft?"已有输入；示例不会覆盖你的内容。":"仅填写表单；不会发送模型或提交任务。";
}

// A timed-out POST may have reached the durable ledger. Never retry it.
// Advance/approval run bounded core subprocesses, so give their response
// more time than local preview/session operations.
function actionResponseTimeout(endpoint){return endpoint==="advance"||endpoint==="approve"?180000:15000;}
// Only definite, local input constraints. Do not rewrite user text or replace
// the authoritative server validation (including whitelist and privacy checks).
function updateSourceGuidance(){
 let value=$("source").value,allowed=Array.from($("sources").options,o=>o.value);
 let reason=!value?"请选择白名单中的完整网址。":!allowed.includes(value)?"网址必须与白名单选项完全一致，不附加查询参数或片段。":"";
 $("source-guidance").textContent=reason||"来源匹配白名单；服务器仍会独立核验。";
 $("source-guidance").className=reason?"warn":"muted";
 $("source").setAttribute("aria-invalid",String(Boolean(reason)));
 return reason;
}
function textAssessment(value){
 let chars=Array.from(value).length,bytes=new TextEncoder().encode(value).length,reason="";
 if(chars<40||chars>500)reason="请输入 40–500 个字符。";
 else if(bytes>1000)reason="UTF-8 超过 1000 字节；请缩短摘要，中文通常占多个字节。";
 else if(value!==value.trim())reason="请删除首尾空白。";
 else if((value.match(/\n/g)||[]).length>3)reason="最多允许 3 个换行。";
 else if(value.normalize("NFKC")!==value)reason="存在全角或兼容字符、未规范组合字符；请手动修正，例如改用半角逗号。不会自动改写。";
 else if(/[\p{So}\p{Cs}]/u.test(value))reason="存在不支持的表情或其他符号；请手动修正。";
 return {chars,bytes,reason};
}
function updateTextBudget(){
 let a=textAssessment($("text").value);
 $("text-budget").textContent="字符 "+a.chars+" / 500 · UTF-8 "+a.bytes+" / 1000 字节";
 $("text-guidance").textContent=a.reason||"基础检查通过；服务器仍会独立核验字符、来源及隐私。";
 $("text-guidance").className=a.reason?"warn":"muted";
 return a;
}

// A draft stays in this page only. Do not save it or authorize a different
// session automatically; changing text, selection or state clears consent.
function capacityHint(d){
 let c=d?.capacity,node=$("session-capacity");
 if(!d?.registry_ok||!c){node.textContent="尚未核实会话容量。";node.className="muted";return;}
 let text="会话 "+c.sessions_used+" / "+c.sessions_max+" · 管理操作 "+c.operations_used+" / "+c.operations_max+" · 登记记录 "+c.bytes_used+" / "+c.bytes_max+" 字节。";
 let selected=$("session-list").value,blocked=selected!==d.session_id&&!c.open_available.includes(selected);
 if(c.operations_used>=c.operations_max)text+=" 已达到管理操作上限；不能新建或切换。当前任务仍可查看、刷新及按原权限下载。";
 else{
  if(c.sessions_used>=c.sessions_max)text+=" 会话已满；仍可切换符合剩余容量的现有会话。";
  if(c.new_block_reason==="byte_limit")text+=" 登记记录字节容量不足，不能新建。";
  if(blocked)text+=" 所选会话的登记记录字节容量不足，不能安全切换；可选仍符合容量的其他会话。";
  else if(c.open_available.length<d.sessions.length-1)text+=" 部分会话的切换记录超出字节容量。";
 }
 node.textContent=text;node.className=(c.new_block_reason||blocked||c.open_available.length<d.sessions.length-1)?"warn":"muted";
}
function updateSwitchGuard(reset=false){
 let canSwitch=confirmed&&!busy&&snapshot?.managed===true&&snapshot.registry_ok===true&&snapshot.capacity?.open_available.includes($("session-list").value)&&$("session-list").value!==snapshot.session_id;
 let needsDiscard=canSwitch&&snapshot.state===null&&($("source").value!==""||$("text").value!=="");
 if(reset||!needsDiscard)$("draft-switch-check").checked=false;
 $("draft-switch-confirm").hidden=!needsDiscard;
 $("draft-switch-check").disabled=!needsDiscard;
 $("open-session").disabled=!canSwitch||(needsDiscard&&!$("draft-switch-check").checked);capacityHint(confirmed?snapshot:null);
}
function validateSnapshot(d){
 if(!d||typeof d!=="object"||Array.isArray(d)||!("state" in d)||typeof d.token!=="string"||!/^[a-f0-9]{64}$/.test(d.token)||(d.revision!=="empty"&&!(typeof d.revision==="string"&&/^[a-f0-9]{64}$/.test(d.revision))))throw Error("状态响应格式无效");
 if(typeof d.provider_file_available!=="boolean")throw Error("本机CLI状态响应格式无效");
 if(d.state!==null&&(!d.state||!["preview","failed","awaiting_approval","PASS"].includes(d.state.phase)))throw Error("状态阶段无效");
 if(d.managed===true&&(!Array.isArray(d.sessions)||!d.sessions.includes(d.session_id)||typeof d.registry_ok!=="boolean"))throw Error("会话响应格式无效");
 if(d.managed===true&&d.registry_ok){
  let c=d.capacity;
  if(!c||!["sessions_used","sessions_max","operations_used","operations_max","bytes_used","bytes_max"].every(k=>Number.isSafeInteger(c[k])&&c[k]>=0)||c.sessions_used!==d.sessions.length||c.sessions_used>c.sessions_max||c.operations_used>c.operations_max||c.bytes_used>c.bytes_max||typeof c.new_available!=="boolean"||![null,"session_limit","operation_limit","byte_limit"].includes(c.new_block_reason)||c.new_available!==(c.new_block_reason===null)||!Array.isArray(c.open_available)||c.open_available.some(x=>x===d.session_id||!d.sessions.includes(x))||new Set(c.open_available).size!==c.open_available.length)throw Error("会话容量响应格式无效");
 }

 return d;
}
// Never label cached proof as a currently verified state. Keep unsent local text
// in its original page only; no hidden persistence or authorization transfer.
function unconfirmed(message){
 confirmed=false;
 for(let id of ["source","text","create","send-check","advance","download-report","session-list","open-session","new-session-check","new-session"])$(id).disabled=true;
 $("send-check").checked=false;$("new-session-check").checked=false;updateSwitchGuard(true);$("workspace").textContent="状态未知";$("model").textContent="—";$("count").textContent="—";$("verified").textContent="未知";
 for(let id of ["tasks","approval","result","receipt"])$(id).replaceChildren(el("p","当前服务状态未核实，之前的结果不代表本次验真。","warn"));
 $("events").textContent="当前状态未知";$("download-status").textContent="未能确认当前验真状态，不可下载。";
 $("provider-status").textContent="本机CLI状态未知；不可发送模型。";$("notice").textContent=message;$("status-freshness").textContent="当前状态未知；旧回执不代表本次核实。";$("refresh").disabled=busy;updateExperience();
}
async function readStatus(){
 let controller=new AbortController(),timer=setTimeout(()=>controller.abort(),STATUS_TIMEOUT_MS);
 try{let r=await fetch("/api/status",{signal:controller.signal,cache:"no-store"});if(!r.ok)throw Error("本地状态读取失败");return validateSnapshot(await r.json());}
 finally{clearTimeout(timer)}
}
function showConfirmed(d){confirmed=true;render(d);$("refresh").disabled=false;$("status-freshness").textContent="最近本机成功核实："+new Date().toLocaleTimeString()+"；非实时监测，每次操作仍由服务端重新核验。";}

function receiptTime(r){if(r?.time_basis==="api_acceptance"&&r.accepted_utc)return "服务端接受时间（UTC）："+r.accepted_utc;if(r?.time_basis==="legacy_file_created"&&r.record_created_utc)return "旧版未保存明确点击时间；回执文件创建时间（UTC）："+r.record_created_utc;return "旧版未保存明确点击时间。";}
function receiptPanel(s){let box=el("div",undefined,"receipt-panel");box.append(el("h3","持久授权与验收回执"));
let c=s?.consent_receipt,m=s?.model_receipt,a=s?.approval_receipt;
if(c?.verified&&c.status==="accepted"){box.append(el("b","✓ 已明确同意（持久回执已核）","ok"),el("p",receiptTime(c)),el("p","输入 SHA-256"),el("code",c.input_hash));}
else box.append(el("b",s?.phase==="failed"?"同意回执未能确认":"尚未明确同意","warn"),el("p","仅勾选并提交才登记同意；刷新不会自动发送。"));
if(m?.status==="response_confirmed")box.append(el("b","✓ 模型调用：1 次已回执","ok"),el("p",m.elapsed_ms+"ms · 绑定同一输入 SHA"));else if(m?.status==="dispatch_unconfirmed")box.append(el("b","模型派发已登记，完整回执未确认","warn"));else box.append(el("b","模型调用：未确认或尚未分派","muted"));
if(a?.status==="verified")box.append(el("b","✓ 本地审批与产物已验真","ok"),el("p",receiptTime(a)),el("code",a.hash));else if(a?.status==="waiting")box.append(el("b","等待独立本地批准","warn"),el("code",a.hash));else if(a?.status==="submitted_unconfirmed")box.append(el("b","本地审批已登记，执行仍未确认","warn"));else box.append(el("p","本地审批：尚未就绪或不可确认。","muted"));
$("receipt").replaceChildren(box);}

function renderSessions(d,previous){let enabled=d.managed===true;$("session-controls").hidden=!enabled;if(!enabled)return;let changed=displaySession!==d.session_id;displaySession=d.session_id;let selected=$("session-list").value;$("current-session").textContent=d.session_id;let list=$("session-list");list.replaceChildren();for(let id of d.sessions){let o=el("option",id===d.session_id?"当前 · "+id:id);o.value=id;list.append(o)}list.value=!changed&&d.sessions.includes(selected)?selected:d.session_id;list.disabled=busy||d.registry_ok===false;$("open-session").disabled=busy||d.registry_ok===false||list.value===d.session_id;$("new-session-check").checked=false;$("new-session-check").disabled=busy||d.registry_ok===false||d.capacity?.new_available!==true;$("new-session").disabled=true; if(changed){$("source").value="";$("text").value="";$("download-status").textContent="仅验真 PASS 后可下载。";}}
function render(d){let previous=snapshot;renderSessions(d,previous);snapshot=d;let s=d.state,phase=s?.phase,providerOkay=d.provider_file_available===true;$("provider-status").textContent=providerOkay?"已找到可执行的官方 Codex CLI 文件；不代表已登录或模型可用。":"未找到可执行的官方 Codex CLI；仍可创建预览、查看旧报告，修复本机安装后点击刷新状态。";$("workspace").textContent=d.task_id||"尚未创建";for(let name of ["source","text","create"])$(name).disabled=busy||!!s;
if(s?.source_url)$("source").value=s.source_url;if(s?.text)$("text").value=s.text;
$("send-check").checked=Boolean(s?.consent_receipt?.verified&&s.consent_receipt.status==="accepted");$("send-check").disabled=busy||!providerOkay||phase!=="preview";$("advance").disabled=busy||!providerOkay||phase!=="preview"||!$("send-check").checked;receiptPanel(s);$("download-report").disabled=busy||phase!=="PASS"||!s?.proof;if(phase!=="PASS")$("download-status").textContent="当前报告未验真或状态未知，不可下载。";
$("model").textContent=s?.model?(s.model.elapsed_ms/1000).toFixed(2)+"s":"—";$("count").textContent=phase==="PASS"?"2 / 2":"0 / 2";$("verified").textContent=phase==="PASS"?"PASS":"—";
for(let name of ["tasks","approval","result"])$(name).replaceChildren();$("events").textContent=JSON.stringify(s?.events||{},null,2);
let t=el("div",undefined,"card");t.append(el("h3","本地输入预览"),el("p",s?.source_url||"尚未创建"),el("p",s?.text||"用户输入尚未发送"),el("code",s?.input_hash||"输入哈希待生成"));$("tasks").append(t);
if(s?.reason)$("tasks").append(el("p",s.reason,"warn"));
if(phase==="awaiting_approval"){let b=el("div",undefined,"approval");b.append(el("b","完整动作哈希："),el("code",s.hash),el("pre",s.report));let c=el("input");c.type="checkbox";c.id="approval-check";let l=el("label"," 我核对并批准这一次本地写入");l.prepend(c);let btn=el("button","批准一次本地任务");btn.disabled=true;c.onchange=()=>btn.disabled=busy||!c.checked;btn.onclick=()=>act("approve",{role:"real",hash:s.hash});b.append(l,btn);$("approval").append(b)}
else $("approval").append(el("p","暂无待审批操作。","muted"));
if(s?.model){let q=el("div",undefined,"result-summary");q.append(el("b","真实模型回执"),el("p",s.model.elapsed_ms+"ms · 工具事件 "+s.model.observed_tool_events));$("result").append(q)}
if(phase==="PASS"){let q=el("div",undefined,"result-summary");q.append(el("strong","PASS"),el("p",s.proof.bytes+" bytes"),el("code",s.proof.sha256));$("result").append(q,el("pre",s.report))}
else $("result").append(el("p","报告将在验真后显示。","muted"));updateSourceGuidance();updateTextBudget();updateSwitchGuard(true);updateExperience();}
async function downloadReport(){
 if(busy||!confirmed||snapshot?.state?.phase!=="PASS"||!snapshot.state.proof)return;
 busy=true;let prev=snapshot,id=++requestSerial,label=prev.session_id||"local";unconfirmed("正在重新验真报告…");$("download-status").textContent="正在重新验真并下载报告…";
 let controller=new AbortController(),timer=setTimeout(()=>controller.abort(),STATUS_TIMEOUT_MS);
 try{
  let headers={"X-Workspace-Token":prev.token,"X-Revision":prev.revision,"X-Report-SHA256":prev.state.proof.sha256};if(prev.managed)headers["X-Session-ID"]=prev.session_id;
  let response=await fetch("/api/report-download",{headers,signal:controller.signal,cache:"no-store"});if(!response.ok)throw Error("报告尚未通过重新验真或会话已变化，请刷新。");
  let data=await response.arrayBuffer();if(data.byteLength!==prev.state.proof.bytes)throw Error("文件字节数不匹配");
  let hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",data)),x=>x.toString(16).padStart(2,"0")).join("");if(hash!==prev.state.proof.sha256)throw Error("文件 SHA-256 不匹配");
  if(id!==requestSerial)return;
  let u=URL.createObjectURL(new Blob([data],{type:"text/plain;charset=utf-8"}));let link=document.createElement("a");link.href=u;link.download="hezhou-report-"+label+".txt";document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(u),1000);
  busy=false;showConfirmed(prev);$("download-status").textContent="文件已交给浏览器下载；本机字节及 SHA-256 校验通过。";
 }catch(error){if(id===requestSerial){busy=false;unconfirmed("未能确认当前状态："+error.message+" 请点击刷新状态。");}}
 finally{clearTimeout(timer)}
}
async function refresh(){
 if(busy)return;busy=true;let id=++requestSerial;unconfirmed("正在重新核实本机状态…");
 try{let d=await readStatus();if(id!==requestSerial)return;busy=false;showConfirmed(d);$("notice").textContent="状态已读取。";}
 catch(e){if(id===requestSerial){busy=false;unconfirmed("未能确认当前状态：本地服务失联、响应无效或读取超时。请点击刷新状态。");}}
}
async function act(endpoint,extra={}){
 if(busy||!confirmed||!snapshot)return;busy=true;let prev=snapshot,id=++requestSerial;unconfirmed("正在执行，请勿重复操作…");
 let controller=new AbortController(),timer=setTimeout(()=>controller.abort(),actionResponseTimeout(endpoint));
 try{let event_id=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,"0")).join("");let headers={"Content-Type":"application/json","X-Workspace-Token":prev.token};if(prev.managed)headers["X-Session-ID"]=prev.session_id;let r=await fetch("/api/"+endpoint,{method:"POST",headers,body:JSON.stringify({revision:prev.revision,event_id,...extra}),signal:controller.signal});let d=await r.json();if(!r.ok){
   if(r.status===400&&endpoint==="create"&&d.create_error==="input_rejected_before_write"&&typeof d.error==="string"){
    // A definite pre-write validation rejection is not a successful create.
    // Verify the unchanged blank session before unlocking the existing draft.
    // The GET is read-only; never retry the POST or transfer consent.
    let verified=await readStatus();if(id!==requestSerial)return;
    if(prev.state!==null||verified.state!==null||verified.token!==prev.token||verified.revision!==prev.revision||verified.managed!==prev.managed||verified.session_id!==prev.session_id||verified.registry_ok===false)throw Error("服务状态已变化");
    busy=false;showConfirmed(verified);$("notice").textContent=d.error+" 已重新核实同一空白会话；可修改原草稿，没有重试操作。";return;
   }
   if(r.status===400&&(endpoint==="new-session"||endpoint==="open-session")&&["session_limit","operation_limit","byte_limit"].includes(d.capacity_error)&&typeof d.error==="string"){
    // A typed capacity rejection is definite, not uncertain dispatch. Only
    // re-read status once; never retry the rejected write.
    let message=d.error,verified=await readStatus();if(id!==requestSerial)return;busy=false;showConfirmed(verified);$("notice").textContent=message+" 已重新核实当前状态；没有重试操作。";return;
   }
   throw Error(d.error||"操作未确认");
  }d=validateSnapshot(d);if(id!==requestSerial)return;busy=false;showConfirmed(d);$("notice").textContent="操作完成："+(d.state?.phase||"空白会话");if(endpoint==="create")$("stage2").scrollIntoView({block:"start"});else if(endpoint==="approve"&&d.state?.phase==="PASS")$("stage3").scrollIntoView({block:"start"});}
 catch(e){if(id===requestSerial){busy=false;unconfirmed(controller.signal.aborted?"操作回执等待超时；服务可能仍在执行或已经提交。请点击刷新状态核实；不会自动重试操作。":"未能确认当前状态："+e.message+" 请点击刷新状态；不会自动重试操作。");}}
 finally{clearTimeout(timer)}
}
function draftChanged(){$("new-session-check").checked=false;$("new-session").disabled=true;updateSwitchGuard(true);updateExperience();}$("example").onclick=()=>{if(!confirmed||busy||snapshot?.state!==null||$("source").value||$("text").value)return;$("source").value=EXAMPLE_SOURCE;$("text").value=EXAMPLE_TEXT;updateSourceGuidance();updateTextBudget();draftChanged();$("notice").textContent="示例已填入，核对后点击创建本地预览。";$("stage1").scrollIntoView({block:"start"});};$("source").addEventListener("input",()=>{updateSourceGuidance();draftChanged()});$("text").addEventListener("input",()=>{updateTextBudget();draftChanged()});$("create").onclick=()=>{if(!confirmed||busy||snapshot?.state!==null)return;let src=updateSourceGuidance(),a=updateTextBudget();if(src){$("notice").textContent="未向服务发送："+src;return;}if(a.reason){$("notice").textContent="未向服务发送："+a.reason;return;}act("create",{source_url:$("source").value,text:$("text").value});};$("send-check").onchange=()=>{$("advance").disabled=busy||!confirmed||snapshot?.provider_file_available!==true||snapshot?.state?.phase!=="preview"||!$("send-check").checked};$("advance").onclick=()=>{if(confirmed&&snapshot?.provider_file_available===true&&$("send-check").checked)act("advance",{input_hash:snapshot.state.input_hash,consent:"public-text-only-one-subscription-call"})};$("refresh").onclick=refresh;$("download-report").onclick=downloadReport;$("session-list").onchange=()=>updateSwitchGuard(true);$("draft-switch-check").onchange=()=>updateSwitchGuard();$("open-session").onclick=()=>{if(snapshot?.managed&&!$("open-session").disabled)act("open-session",{target:$("session-list").value})};$("new-session-check").onchange=()=>{$("new-session").disabled=busy||!confirmed||snapshot?.registry_ok===false||snapshot?.capacity?.new_available!==true||!$("new-session-check").checked};$("new-session").onclick=()=>{if(snapshot?.managed&&snapshot?.capacity?.new_available===true&&$("new-session-check").checked&&!$("new-session").disabled)act("new-session")};refresh();
