# 前端设计：EvaTeam Workbench

一个本地优先的编码 agent 工作台。目标是让 agent 的工作**可读、可核查、可停下**，
而不是给聊天套一层外壳。

信息结构沿用 Codex 的三栏工作流：左边选线程，中间对话和下指令，右边审阅它改了什么；
视觉身份来自这个项目自己的材料：线程、工具回执、diff、沙箱边界、上下文预算。
材质采用 Glisse 的 Liquid Glass，但只用在「仪器」上，正文仍然铺在安静的画布上。

## 设计方向

**冷蓝工作台（the cold-blue bench）**。深海军蓝的玻璃侧栏压住左缘，雾蓝色的画布
承载对话，右侧审阅面板和底部输入框是同一块玻璃。勃朗迪蓝（`#0070FF`）收进
`#0B63CE` 之后只做一件事：标记当前选择、主操作和正在运行的步骤。工具证据落在
深色终端面板里，和浅色画布形成明确的两层。

### 颜色

| token | 值 | 用途 |
|---|---|---|
| `--canvas` | `#EEF3F9` | 主画布，冷雾蓝 |
| `--surface` | `#F8FBFF` | 输入框、浮层的底 |
| `--navy` | `#0B1D33` | 侧栏、状态条、沙箱卡 |
| `--ink` | `#102136` | 正文标题 |
| `--ink-muted` | `#566C84` | 次要文本 |
| `--rule` | `#D3DFEB` | 分隔线、控件边界 |
| `--blue` | `#0B63CE` | 强调色：选中、链接、主按钮 |
| `--brandeis` | `#0070FF` | 品牌蓝，少量用于光晕与焦点 |
| `--blue-soft` | `#E7F0FD` | 选中行、徽标底 |
| `--code-bg` | `#0B1A2B` | 工具输出、diff、代码块 |
| `--oxide` | `#BD3F43` | 错误、删除行 |
| `--sage` | `#19794F` | 工具成功、添加行 |

### 字体

- **Instrument Sans** —— 界面骨架、按钮、标签（11–14px），也承担助手正文
  （14.5px / 1.68）。不引入衬线字体。
- **中文正文** —— 内容检测到汉字后自动标记 `lang="zh-CN"`，切换到
  PingFang SC / 思源黑体 / Microsoft YaHei 回退栈，正文行高 1.82，关闭负字距，
  启用严格断行与标点避头尾。英文 UI 仍走 Instrument Sans。
- **JetBrains Mono** —— 路径、命令、工具输出、diff、token 数（9–11.5px）。

### 版式

```
┌──────────────────┬──────────────────────────────────────────────┬────────────────┐
│  EvaTeam    0.1  │  Ship the desktop workbench    idle          │ Files Changes Context │
│  + New thread ⌘N │  ──────────────────────────────────────────  │                │
│                  │  ● You                                       │  EvaTeam       │
│  TODAY           │  ┌ Add a desktop workbench to EvaTeam… ────┐ │  branch develop│
│  ▸ Ship the…  17m│  └──────────────────────────────────────────┘ │  ▾ frontend    │
│  ▸ Why compact… 2h│  ✦ Eva  Qwen3.8-27B            15:36        │    ▾ src       │
│  YESTERDAY       │  I'll read the loop's event surface…         │      main      │
│  ▸ Check the…   1d│                                              │  Context 38%   │
│                  │  ┌ read src/loop/loop_engine.py ─── 240ms ▸┐ │  ▓▓▓▓▓░░░░░    │
│  THIS WEEK       │  ┌ bash ls -la frontend ─────────── 180ms ▸┐ │                │
│  ▸ Show token…  2d│                                              │  Sandbox       │
│                  │  ┌ composer ───────────────────────────────┐ │  workspace-…   │
│  ▸ Archived      │  │ Ask Eva to change this workspace…       │ │  bash: kernel  │
│                  │  │ [+] [workspace-write] [model]      [↑] │ │  files: guarded│
├──────────────────┴──────────────────────────────────────────────┴────────────────┤
│  ● Bridge live   ~/temp/EvaTeam   develop  6 changed     98.2k / 256k (38%)  v0.2.0 │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- 侧栏 264px，右栏 326px；对话列宽上限 812px，居中。
- 用户消息是浅蓝色圆角块；助手正文直接铺在画布上，没有气泡。
- 工具回执折叠成一行（名称、目标、耗时），展开后是深色终端。
- 除玻璃面板（18px）与输入框（18px）外，圆角不超过 14px。
- 状态条是深海军蓝，始终展示真实的分支、改动、token 与沙箱状态。

### 材质与组件

- 使用 [`glisse`](https://glisse.kelvinzhang.ca) 的 Liquid Glass：`Sidebar`、`Toolbar`、
  `Button`、`SegmentedControl`、`Select`、`SearchField`、`Progress`、`Spinner`、
  `Modal` 与 `Glass`。
- 玻璃只用在仪器上：侧栏、顶栏控件、输入框、审阅面板、命令面板、审阅抽屉、设置弹窗。
- 对话正文、工具回执头部、文件树保持无玻璃的平面层，保证长时间阅读。
- 页面只有一块环境背景（`data-glisse-backdrop`：冷雾渐变、两团蓝色光晕、极淡网格），
  玻璃的折射、霜化和边缘高光都从它取像素。
- 所有玻璃主题走 `--lg-*` 变量（`tokens.css`），不直接覆盖组件的背景、边框或阴影。
- 应用固定为浅色外观（`<html data-theme="light">`），因为界面只有一套设计；
  系统深色模式不会把玻璃变量切成另一套。

### 原则

1. 玻璃是结构，不是装饰：只有可操作的容器获得材质，内容保持安静。
2. 颜色靠材料的层次：海军蓝托底、雾蓝承载、勃朗迪蓝标记、深色面板放证据。
3. 工具证据用排版而不是图标墙：路径、命令、退出码、diff 都在等宽栏里。
4. 右栏只展示真实状态；没有数据就写空状态，不造假指标。
5. 动效只保留提示性的几处：运行中的 spinner、流式光标、空状态淡入。
   `prefers-reduced-motion` 下全部关闭。

## 与「通用 AI 界面」的距离

- 没有暖奶油底 + 高对比衬线标题 + 陶土色。
- 没有近黑背景 + 单一荧光绿的「开发者主题」。
- 没有全大写 eyebrow 标签、01/02/03 编号、统一的 SaaS 卡片网格。
- 没有渐变装饰；唯一的渐变是环境背景和玻璃边缘的光。
- 玻璃压在真实的画布与内容上，不是给平面白色页面描一圈边。

## 落地

实现位于 [`frontend/`](../frontend/)，界面截图在
[`docs/screenshots/`](screenshots/)：

- [线程与工具回执](screenshots/workbench-thread.png)
- [空状态](screenshots/workbench-empty.png)
- [上下文预算与沙箱](screenshots/workbench-workshop.png)
- [diff 审阅](screenshots/workbench-diff.png)

应用图标是深海军蓝玻璃方块上的勃朗迪蓝「E」折带，打包用
`frontend/resources/icon.icns`，侧栏品牌位使用同一枚徽标。

前端消费的是 loop 已经发出的 AG-UI 事件，没有为 UI 另造一套协议。桥只负责
SSE、workspace 读取与一次性 token；loop、日志、沙箱仍然是后端的职责。

预览不带后端的工作台：

```bash
cd frontend
pnpm build
python3 -m http.server 4173 -d out/renderer
# http://127.0.0.1:4173/?demo=1
```
