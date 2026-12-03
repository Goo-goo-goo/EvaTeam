# EvaTeam Workbench

EvaTeam 的桌面前端：Electron + React + TypeScript。它消费 EvaTeam loop 已经发出的
AG-UI 事件，不实现第二个 agent。

![Thread view](../docs/screenshots/workbench-thread.png)

## 为什么是三层

```
Electron main ──spawn──> src/main.py ──AG-UI SSE──> renderer
     │                         │
     │ per-launch token        └─ loop / workspace / session log
     └─ IPC: context, reveal, config
```

- **main** 只做进程生命周期、原生窗口能力和 IPC。它不碰 workspace 文件。
- **preload** 把 `window.eva` 暴露给渲染进程：server URL、一次性 token、配置路径。
- **renderer** 只读 API，不直接读文件、不起进程。所有文件与 git 能力都在桥里。

桥绑定 `127.0.0.1`。桌面壳每次启动生成随机 token，所有非 health 路由都要求
`X-EvaTeam-Token`。

## 运行

```bash
# 在仓库根目录
uv sync

cd frontend
pnpm install
pnpm dev
```

主进程会解析仓库根（`app.getAppPath()` 的上一级），优先使用
`<workspace>/.venv/bin/python`，找不到时回退到 `python3`。它把
`EVATEAM_SERVER_READY <url>` 从 stdout 读出来之后才让页面拿到上下文。

生产构建：

```bash
pnpm typecheck
pnpm build
pnpm preview        # electron-vite 预览 out/
```

打包成 `.dmg`：

```bash
pnpm dist
```

这会先构建 `packaging/dist/evateam-server`，再调用 electron-builder；产物在
仓库根目录 `release/`。打包版不依赖目标机器上的 Python，第一次启动会要求选一个
workspace。细节见 [packaging/README.md](../packaging/README.md)。

单独试渲染层（不带 Electron）：

```bash
pnpm build
python3 -m http.server 4173 -d out/renderer
# http://127.0.0.1:4173/?demo=1
```

`?demo=1` 使用 `lib/demo.ts` 里的固定线程与 diff；状态栏会显示 `Preview data`。

## 桥的接口

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/health` | 存活检查，不要求 token |
| `GET` | `/api/bootstrap` | provider、工具集、沙箱、线程列表 |
| `GET` | `/api/sessions` | 线程摘要 |
| `POST` | `/api/sessions` | 创建一个草稿线程（第一次 run 才落盘） |
| `GET` | `/api/sessions/:id` | transcript、usage、上下文 |
| `POST` | `/api/sessions/:id/runs` | 发一条消息，返回 `text/event-stream` |
| `POST` | `/api/sessions/:id/stop` | 取消当前 run |
| `GET` | `/api/workspace/tree` | 隐藏 ignored 目录的文件树 |
| `GET` | `/api/workspace/file` | 文本预览 |
| `GET` | `/api/workspace/changes` | `git status` + numstat |
| `GET` | `/api/workspace/diff` | 单文件 unified patch |

SSE 帧就是 `ag_ui.encoder.EventEncoder` 的输出：`data: {"type": "...", ...}\n\n`。
渲染层只认识这些事件：

| 事件 | UI 反应 |
|---|---|
| `RUN_STARTED` / `RUN_FINISHED` | 线程状态、计时、停止按钮 |
| `TEXT_MESSAGE_START/CONTENT/END` | 追加 Eva 的 Markdown 正文，流式 |
| `TOOL_CALL_START/ARGS/END` | 新建工具回执，收集 JSON 参数 |
| `TOOL_CALL_RESULT` | 填充输出；`rawEvent.isError` 决定红色错误态 |
| `RUN_ERROR` | 在线程尾部追加错误块，保留已完成的回合 |
| `CUSTOM evateam.round` | 更新 token 总量、上下文占用、round 数 |
| `CUSTOM evateam.cancelled` | 标注被用户停止 |
| `STATE_SNAPSHOT` | `snapshot.todos` 更新输入框上方的计划条 |

`round` 事件不是一个「回合结束」的提示，而是服务端 meter 的真实测量值。历史记录
重放时，`GET /api/sessions/:id` 的 `context.tokens` 也来自日志里的
`{"type": "context"}` 行，而不是重新用字符数猜。

## 目录

```
frontend/
  electron.vite.config.ts
  src/main/index.ts          # 窗口、Python 子进程、IPC
  src/preload/index.ts       # contextBridge
  src/renderer/
    index.html
    src/
      App.tsx                # 布局、全局快捷键
      store.ts               # zustand：线程、SSE reducer、workspace 视图
      types.ts
      lib/api.ts             # REST + SSE 客户端
      lib/conversation.ts    # 事件 -> ThreadItem、历史 -> ThreadItem
      lib/format.ts
      lib/demo.ts            # ?demo=1 的固定数据
      components/            # rail / conversation / tool slip / workshop / palette
      styles/tokens.css      # 颜色、字体、尺寸
      styles/app.css
```

## 设计系统

完整的视觉理由在 [docs/frontend.md](../docs/frontend.md)。实现上只需要记住：

- 勃朗迪蓝 `#0070FF` 收到 `#0B63CE` 做唯一强调色；画布 `#EEF3F9`，侧栏与状态条
  `#0B1D33`，工具输出与 diff 是 `#0B1A2B` 的深色面板。
- Instrument Sans 做 UI 和 Eva 的正文，JetBrains Mono 做证据。没有衬线字体。
- 中文内容自动标记 `lang="zh-CN"`，切换 PingFang SC / 思源黑体等 CJK 字体，
  正文行高 1.82，关闭负字距，启用严格断行与标点避头尾；英文 UI 不受影响。
- 玻璃材质来自 `glisse`：`Sidebar`、`Toolbar`、`Glass`、`Button`、`SegmentedControl`、
  `Select`、`SearchField`、`Progress`、`Spinner`、`Modal`。
- 玻璃只给侧栏、顶栏控件、输入框、审阅面板和浮层；对话正文、工具回执头部、
  文件树保持平面，保证长时间阅读。
- 主题只改 `--lg-*` 变量；应用固定 `<html data-theme="light">`，不跟随系统深色。
- 应用图标在 `resources/icon.icns`；侧栏品牌位使用同一枚玻璃 E 徽标。
- 视觉动效只保留运行态 spinner、流式光标、空状态淡入；`prefers-reduced-motion`
  下全部关闭。
- 所有字体通过 `@fontsource` 本地打包，不请求 CDN。

## 已知边界

- 子 agent 没有 UI；目前一条线程一个 loop。
- 没有 approval 弹窗，因为 loop 还没有 approval seam。
- Runtime 面板只读。改 provider / sandbox 需要编辑 TOML 并重启。
- 打包版第一次启动需要选择 workspace；它会记在 `~/Library/Application Support/EvaTeam/workspace.txt`。
- 计划条在重载时从最后一条成功的 `todo` 工具调用重放；压缩把那条调用丢掉后，计划不会恢复。
- 打包产物是 arm64、ad-hoc 签名、未公证；没有自动更新与 Intel 版本。
- 文件树最多 4 层，单次 600 个节点；超出会截断。大仓库可以改成懒加载。

## 排错

**The bridge is not answering**

```bash
uv sync
cd src && uv run python -m main --workspace .. --port 8765
```

如果单独启动时没问题，问题通常在 Electron 解析 workspace 或 Python 路径。可以用
`EVATEAM_WORKSPACE=/path/to/repo` 和 `EVATEAM_PYTHON=/path/to/python` 覆盖。

**Electron 没有二进制**

pnpm 10 默认不执行依赖的 install script。本项目在 `package.json` 里声明了
`pnpm.onlyBuiltDependencies: ["electron", "esbuild"]`；若旧环境仍然缺二进制：

```bash
node node_modules/electron/install.js
```

**改了后端但 UI 没变**

桥是 Electron 主进程的子进程，重启 `pnpm dev` 才会重新导入 Python 模块。
前端改动由 Vite HMR 处理，不需要重启。
