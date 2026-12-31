# Nucleus / 核舟 Agent-Core — V0.5 Local Console

**Experimental offline prototype · local only · NO-GO for real-model and production use**

核舟是一个可运行的本地智能体任务调度体验原型。当前 V0.5 提供连接真实本地合成任务账本的只读驾驶台；三项固定合成个人消费任务可经明确审批后写入报告，并独立核验实际文件。没有真实模型调用、外部工具、生产数据、支付或网络服务。

## 快速运行（macOS，现有 Python 3，标准库）

在终端进入本仓库目录：
```sh
bash start_demo.sh
```
普通浏览器打开 http://127.0.0.1:8765/ 。脚本在个人 Documents 中新建一个独立的 `agent-demo-*` 合成工作区，初始化三项任务并仅运行至待审批。启动后会打印另开终端用的 `cd` 和 `export W=...` 命令。将它复制到另一终端，再使用页面的复制命令。页面只读：点击按钮只复制 CLI 文本，不批准、启动、暂停或恢复。明确执行 CLI 后，点击刷新观察实际账本。Ctrl+C 关闭网页服务；不会删除工作区。若端口占用，使用另一端口：
```sh
python3 -B -S monitor.py --workspace "$W" --port 8766
```
访问对应的 127.0.0.1 地址。不要向公网、局域网或远程设备暴露该服务。

## 操作和证据

- 合成任务：每日费用汇总、分类明细、退款核查。合成5笔数据，不是个人真实财务。
- 暂停、退出、恢复保留 SQLite 队列状态；暂停在当前有界运行轮结束后生效，不是中断进程。每次 `work` 仅执行有限轮次，不会常驻自动跑。
- 审批必须按任务的完整 SHA256、待审批内容和独立事件 ID 明确操作；运行后读回文件的字节数与 SHA256。历史成功文件不再完整时显示验真失效且不会自动重写。
- 控制台仅绑定 127.0.0.1，GET /api/status 每次读取独立合成账本。写 HTTP 方法、未知路径和非指定 Host 被拒；失败返回503并隐藏旧内容。无公网请求、外部资源、遥测。
- 原子文件发布由已验证 Mac 原语实现：同目录私有暂存、内容与身份核验、无覆盖原子改名、目录同步、严格恢复。非支持平台/卷必须阻断，不回退覆盖。只验证本机 Mac 环境，其他平台未验证。

## 独立复跑测试

```sh
python3 -B -S -m unittest discover -v
```
测试全部使用系统临时目录与合成数据。提供原6项队列体验测试和新增4项监控测试；若本机已有 Chrome，监控测试还实际读取两种浏览器 DOM 状态，独立临时浏览器配置限制外部域名解析。若缺 Chrome，相应测试报告 skip；不要求安装，不进行真实模型调用。

## 文件说明与边界

- `agent.py`、`local_tools.py`、`daily_queue.py`：离线执行器与有界队列（从独立已验证候选复制，字节未改）。
- `monitor.py`、`index.html`、`style.css`、`app.js`：只读本机控制台。
- `start_demo.sh`：新建隔离合成队列并启动只读控制台。
- `test_daily_queue.py`、`test_monitor.py`：独立测试。
- 未包含模型适配器、真实模型调用凭据、真实记录、截图、日志、账户资料、公司数据或既有数据库。当前不提供真实模型规划、不调用任意工具、非永久后台、无生产部署。没有为此源码选择开源许可或授予额外公开分发权利。

## English summary

Nucleus Agent-Core V0.5 Local Console is an experimental, local-only, offline prototype for observing a real synthetic task ledger. Run `bash start_demo.sh` on a supported Mac with existing Python 3, then open the loopback URL above. The dashboard is read-only; explicitly copy and run the shown CLI commands for controls/approvals. A synthetic task requires the original approval hash, then records and independently verifies its result. Pause is a scheduling policy at bounded round boundaries, not a running-process interruption.

No real provider, arbitrary external actions, actual financial records, public hosting, permanent background worker, or production deployment is included or authorized. The demo is **NO-GO** for real-provider and production use. No open-source license is selected. Tests operate on isolated temporary synthetic workspaces.
