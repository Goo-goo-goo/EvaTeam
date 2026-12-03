# EvaTeam

一个本地优先的编码 agent。一个 workspace、一个 loop、一条可回看的线程。

EvaTeam 的核心是一个 provider 无关的 agent harness：结构化工具、可插拔沙箱、
追加式 JSONL 会话日志，以及一套 AG-UI 事件流。桌面工作台是这个 harness 的一个
视图，不是第二个运行时。

![EvaTeam workbench](docs/screenshots/workbench-thread.png)

## 目录

| 路径 | 是什么 |
|---|---|
| `src/loop/` | 固定状态机的 agent loop：prepare → request → tools → settle |
| `src/runtime/` | workspace、sandbox、provider、session log、token meter |
| `src/plugins/context/` | 上下文装配、压缩阶梯、工具输出保留 |
| `src/tools/` | `read` / `write` / `edit` / `bash` 等结构化工具 |
| `src/main.py` | loop 与桌面 UI 之间的本地 HTTP / SSE 桥 |
| `frontend/` | Electron + React + TypeScript 的桌面工作台，玻璃材质来自 Glisse |
| `docs/design/` | 架构决策记录 |
| `docs/frontend.md` | 前端设计方向与视觉系统 |

## 快速开始

需要 Python 3.14、[uv](https://docs.astral.sh/uv/)、Node 22.12+ 和 pnpm。

```bash
uv sync

cd frontend
pnpm install
pnpm dev
```

`pnpm dev` 会做三件事：启动 Vite、启动 Electron、由 Electron 主进程拉起
`src/main.py`。工作台会自动打开最近的一条线程；没有线程时，从空状态开始。

首次运行会在 `~/.evateam/config.toml` 写一份用户配置。至少填上 provider 的
`base_url`、`model` 和 `api_key`：

```toml
[provider]
name = "openai"
base_url = "https://api.deepseek.com/v1"
model = "deepseek-chat"
api_key = "..."

[model]
max_input_tokens = 128000
max_output_tokens = 8192
```

项目级配置放在 `<workspace>/.evateam/config.toml`，会覆盖用户配置。工作区里的
`tools.preset` 和 `sandbox.mode` 也可以在桌面端的 Runtime 面板里查看。

### 终端界面

不想开桌面应用时，同一个 loop 也接受终端输入：

```bash
cd src
uv run python -m cli --workspace ..
```

### 单独启动桥

```bash
cd src
uv run python -m main --workspace .. --port 8765
```

不带 `--token` 时绑定在 `127.0.0.1`，仅供本机调试；桌面应用每次启动会生成一个
一次性 token。

### 打包 .dmg

```bash
cd frontend
pnpm dist
```

产物在 `release/`：

```text
release/EvaTeam-0.2.0-arm64.dmg
release/mac-arm64/EvaTeam.app
```

打包会把 Python 服务用 PyInstaller 做成单文件二进制，连同 `cl100k_base` 词表
一起放进 `.app`，所以目标机器不需要装 Python。第一次打开需要一个 workspace：
选择后路径会记住，之后可以在命令面板或 Runtime 面板里换。

当前产物是 **arm64、ad-hoc 签名、未公证**。本地生成的 dmg 可以直接打开；分发给别人
时 Gatekeeper 会要求右键打开或手动放行。完整说明见
[packaging/README.md](packaging/README.md)。

## 桌面工作台

- **Thread rail**：每个 workspace 一个追加式 JSONL 会话日志，左栏按时间分组。
- **Conversation**：用户消息是浅蓝色块，Eva 的正文直接铺在雾蓝画布上；没有气泡和竖线。
- **Tool slips**：`read` / `bash` 折叠成一行，`edit` 展开成红绿 diff，输出落在深色终端面板。
- **Workshop**：文件树、git 改动 / diff、上下文预算与沙箱状态，都是玻璃面板。
- **Plan**：`todo` 工具的状态以 `STATE_SNAPSHOT` 流进来，收在输入框上方。
- **Composer**：⌘K 命令面板、模型 / 沙箱入口、停止按钮，整块是玻璃。
- **Runtime**：只读地展示 TOML 里的 provider、workspace、工具集与沙箱策略。

快捷键：

| 键 | 动作 |
|---|---|
| `⌘K` | 命令面板 |
| `⌘N` | 新线程 |
| `⌘B` | 显示 / 隐藏线程栏 |
| `⌘J` | 显示 / 隐藏 Workshop |
| `⌘,` | Runtime 面板 |
| `↵` / `⇧↵` | 发送 / 换行 |

### 预览数据

不带后端也可以看设计：构建后把 `out/renderer` 作为静态目录打开，并加上
`?demo=1`。

```bash
cd frontend
pnpm build
python3 -m http.server 4173 -d out/renderer
# http://127.0.0.1:4173/?demo=1
```

预览数据在 `frontend/src/renderer/src/lib/demo.ts`，状态栏会明确标注
`Preview data`。它不会假装连上了 agent。

更多前端的开发说明在 [frontend/README.md](frontend/README.md)。

## 当前边界

- 一条线程对应一个 agent 循环；子 agent 的运行时还没有接进 UI。
- 审批弹窗尚未实现。loop 里没有 approval seam，UI 也就没有可展示的弹窗。
- Runtime 面板是只读的。改 provider / 沙箱模式仍然要编辑 TOML 并重启。
- 打包产物是 arm64、ad-hoc 签名、未公证；没有自动更新与 Intel 版本。
- 文件工具的写入边界是进程内检查，`bash` 才由内核 seatbelt 包住。这个不对称
  在界面的沙箱卡里写明了，不要在别处把它说成同级保护。

## 测试与检查

```bash
cd frontend && pnpm typecheck && pnpm build
.venv/bin/python -m py_compile src/main.py src/loop/loop_engine.py
```

端到端验证可以走一条真实 provider 的短 prompt；会话会落在
`<workspace>/.evateam/sessions/`，删掉 workspace 就删掉对话。
