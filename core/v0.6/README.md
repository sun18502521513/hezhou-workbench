# 核舟 Agent-Core V0.6 — 三专业角色协作候选
Three deterministic specialist roles, shared offline core. **Experimental, synthetic only. Real provider and production: NO-GO.**

本子目录扩展现有 V0.5 底座，不改变仓库根部的执行器、日常任务队列、控制台或 README。不复制底座代码，不接实际模型或外部工具。三个角色为确定性专业函数，并非三个独立在线AI。项目以固定虚构采购报价数据为例，不是实际订单或付款。

## 协作机制
1. 研究员：根据固定合成报价计算旧/新总额和逐项差额，写入 research.txt。
2. 规划员：待研究成功，独立读回原始文件并通过完整 SHA256 校验后，接收 JSON 和前序证据并形成复核任务优先顺序；写入 planner.txt。未知或失真输入不释放下游。
3. 质检员：再次读取实际前序结果及证据，从合成原始输入独立计算总额、差额与排序，并核对前序 SHA，写入 quality.txt。任何角色仍由根部本地核心的审批、动作额度、原子文件发布、身份/内容验真门禁控制。

每次 advance 至多创建或运行一阶段，批准需明确提供对应任务 hash 与事件 ID，不自动批准、不后台常驻。可以退出后再推进；状态、结果、失败原因均读取隔离本地账本。原有 UI 仍只观察原 V0.5 日常队列，尚未接入此三角色链。

## 如何体验（macOS）
使用已有 Python 3 标准库，不安装额外依赖。在仓库根目录：
```sh
python3 -B -S v0.6/run_role_demo.py
```
此独立演示使用系统临时目录和固定合成数据，模拟测试角色逐项审批，运行真实离线角色函数与本地文件验真，输出 JSON；结束删除临时账本。不会使用个人或企业实际数据，也不会触发外部动作。

要手动控制任务：
```sh
W="$HOME/Documents/agent-demo-roles-unique"
python3 -B -S v0.6/role_workflow.py --workspace "$W" init
python3 -B -S v0.6/role_workflow.py --workspace "$W" advance
python3 -B -S v0.6/role_workflow.py --workspace "$W" status
# 核对任务预览及完整 hash 后，实际输入各自的 hash 和事件 ID
python3 -B -S v0.6/role_workflow.py --workspace "$W" approve research <actual-hash> --event-id approve-research
python3 -B -S v0.6/role_workflow.py --workspace "$W" advance
# 再次 advance 创建 planner，之后 advance 至等待审批，批准后运行；quality 同理
python3 -B -S v0.6/role_workflow.py --workspace "$W" history
```
目标工作区必须全新、绝对规范路径、目录名以 agent-demo-roles- 开始。Mac原有独占改名能力是底座前提；其他平台未验证。无永久后台、动态用户数据、真实模型、外部操作或生产部署能力。

## 独立复跑
```sh
python3 -B -S -m unittest discover -v
python3 -B -S -m unittest discover -s v0.6 -v
```
第一条运行根部原 V0.5 测试，第二条运行协作测试（完整链、原生退出故障恢复、错 hash 与跨角色拒绝、上游文件失真阻断下游、独立质量负例）。所有数据合成且在系统临时工作区运行；原V0.5浏览器测试仅在本机已有Chrome时运行。未选择开源许可证或授权公开分发；本仓库为私有研发候选。
