# 架构设计

一个 provider 无关的 agent harness：**结构化工具 + 可插拔沙箱 + 可选的审批接缝**。

安全边界靠操作系统，不靠进程内的参数检查。理由和完整取舍过程见 [decisions.md](decisions.md)。

## 三层

```
┌──────────────────────────────────────────────────────────┐
│  Loop                                                     │
│  Round / transcript / 工具分发 / 结果回填                  │
└───────┬──────────────────┬──────────────────┬────────────┘
        │                  │                  │
 ┌──────▼──────┐   ┌───────▼────────┐  ┌──────▼──────────┐
 │  Provider   │   │  Tools         │  │  Approval       │
 │  适配器      │   │  read/write/   │  │  (预留，未实现)  │
 │             │   │  edit/ls/grep/ │  │  allowed-once   │
 │             │   │  find/bash     │  │  fail closed    │
 └─────────────┘   └───────┬────────┘  └─────────────────┘
                           │
                   ┌───────▼────────┐
                   │  Sandbox       │  ← 真正的边界在这一层
                   │  policy+backend│     seatbelt / bwrap / none
                   └───────┬────────┘
                           │
                   ┌───────▼────────┐
                   │  Workspace     │  路径解析 + 后端接缝
                   │  (不是边界)     │
                   └────────────────┘
```

三层的分工是**正交**的：

| 层 | 回答的问题 | 强制方式 | 失效时 |
|---|---|---|---|
| Sandbox | 能写哪些路径 | **bash 靠内核，文件工具靠代码** | 写入被拒 |
| Tools | 能用哪些动作、输出多长 | 工具集在启动时固定 | 未知工具返回错误 |
| Approval | 这一次要不要人点头 | 用户一次性授权 | 没人回答 → 拒绝 |

### 一个必须记住的不对称

沙箱有**两条强制路径，强度不同**：

```
bash    → sandbox-exec → 子进程          硬（内核拦）
文件工具 → ConfinedBackend → 路径检查      软（自己的代码拦）
```

因为 `sandbox-exec` 只能包住它启动的进程，agent 进程自己写文件它管不着。

**换来的能力**：每个 session 可以独立切模式，运行中生效。如果整个进程进沙箱，模式就锁死在启动那一刻了。

**代价**：文件工具的栅栏是软的，靠"工具里没有裸 `open()`"这条纪律。详见 [security.md](security.md)。


## 三条不变式

1. **工具不知道沙箱的存在。** 工具只管读写，沙箱是它下面的一层后端。换后端不改工具。
2. **工具集在启动时确定，运行中不变。** 想收窄能力就换预设，不在调用时判。
3. **失败只终止这个调用，不终止整轮。** 错误以 `is_error` 结果回填。

## 和参考项目的关系

| 来源 | 抄了什么 | 没抄什么 |
|---|---|---|
| Claude Code | 结构化工具、编辑的精确匹配 | 判定引擎、auto 模式、分类器 |
| Pi | 工具集预设、截断数字、可执行续读提示 | 无沙箱的取向 |
| DeepSeek Harness | 沙箱接缝、默认最严、enforcement 报告、allowed-once | 插件化服务、平台后端全套 |

完整推理见 [decisions.md](decisions.md)。

## 当前进度

| 状态 | 文件 | 说明 |
|---|---|---|
| ✅ | `src/types/chat.py` | 消息、块、工具声明契约 |
| ✅ | `src/types/errors.py` | `ProviderError` / `ToolError` |
| ✅ | `src/provider/provider.py` | 配置模型 + `BaseProvider` |
| 🚧 | `src/runtime/worksapce/config.py` | 已清空，待写 `WorkspaceConfig` |
| 🚧 | `src/runtime/worksapce/security.py` | `SandboxMode` + `SandboxPolicy` 骨架 |
| ⬜ | `src/runtime/worksapce/sandbox_backend.py` | 空文件，待写 `CommandRunner` |
| 🚧 | `src/session.py` | `Round` / `Session` 骨架，import 待修 |
| ❌ | `truncate.py` | 双上限截断 |
| ❌ | Workspace + 后端接缝 | [workspace.md](workspace.md) |
| ❌ | 工具 | [tools.md](tools.md) |
| ❌ | Loop | [loop.md](loop.md) |
| ❌ | 沙箱后端 | [security.md](security.md) |

**要删的**：`src/runtime/persimmon.py`（判定引擎已废弃）。

## 推进顺序

### P0：能跑起来（不碰沙箱）

| 步 | 做什么 | 验收 |
|---|---|---|
| 1 | `truncate.py` | 双上限、不返回半行、可执行续读提示 |
| 2 | Workspace + `LocalBackend` | 路径解析、读写、macOS 变体回退 |
| 3 | `read` / `write` | 读大文件被截断且能续读 |
| 4 | Loop + FakeProvider | 「模型要读文件 → 执行 → 回填 → 第二轮」跑通 |
| 5 | `bash` | timeout、进程树、输出截断 |
| 6 | `edit` / `grep` / `find` / `ls` | 完整工具集 |
| 7 | 接真 Provider | 端到端收敛 |

### P1：沙箱接缝

| 步 | 做什么 |
|---|---|
| 8 | `SandboxPolicy` 数据 + `Session` 上的 `set_mode()` |
| 9 | `CommandRunner` 协议 + `LocalRunner`；`bash` 只依赖协议 |
| 10 | `FileBackend` 协议 + `ConfinedBackend`（含 canonicalize 后检查） |
| 11 | 两条路径消费**同一个** policy 对象 |

### P2：真沙箱

| 步 | 做什么 |
|---|---|
| 12 | macOS `SeatbeltRunner`（`sandbox-exec`） |
| 13 | `Enforcement` 报告：`bash: kernel` / `files: in_process` |
| 14 | Linux `BwrapRunner`（可选） |

### P3：审批（有 UI 再说）

| 步 | 做什么 |
|---|---|
| 14 | `ApprovalService`，只有 `allowed-once` |
| 15 | 沙箱拒绝后触发一次 escalation |

## 子文档

- [decisions.md](decisions.md) —— **决策记录**：三个参考项目怎么比较、每个选择为什么
- [workspace.md](workspace.md) —— 路径解析与后端接缝
- [tools.md](tools.md) —— 工具集、契约、截断
- [loop.md](loop.md) —— 编排与错误处理
- [security.md](security.md) —— 边界在哪，能防什么
