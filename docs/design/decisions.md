# 决策记录

这份文档记录架构演进的全过程：**考虑过哪些方案、为什么否掉、什么条件下会推翻现在的结论。**

比结论更重要的是推理链——半年后回来看，能知道当时在想什么。

## 时间线

```
第一版  Claude Code 派
        每次调用过一遍判定引擎：deny 规则 → 路径沙箱 → bypass → ask → allow
        → 发现 bash 绕不过去，路径检查形同虚设

第二版  Pi 派
        删掉判定引擎，改用工具集预设（coding / read_only / all）
        → 简单了，但 bash 依然没有任何边界

第三版  DSH 派（当前）
        加一层内核沙箱，把边界从"工具参数"下沉到"进程"
        → 定下之前又分叉一次：整个进程进沙箱（A）还是会话级切模式（B）
        → 选了 B，代价是文件工具只能用软栅栏
```

---

## D1. 要不要 per-call 权限判定引擎

**背景**：最初的设计是一套完整的判定链——deny 规则、路径沙箱、bypass/plan/auto 模式、规则匹配、审计字段。参考 Claude Code。

**选项**

| 方案 | 内容 |
|---|---|
| A | 完整判定引擎（规则 + 模式 + 路径范围 + 分类器） |
| B | 不做，用工具集控制能力 |

**结论**：B（先不做）。

**理由**

1. **有 bash 的时候，整套引擎退化成 1 bit。**

   引擎能管的只有"read 的路径"和"write 的路径"，但 `cat` 一样能读、`echo >` 一样能写。所以路径级判定在 bash 面前全部失效，剩下的唯一产出是"这条 bash 命令要不要问人"。而"要不要问"只有三种实现：全问（用户疯掉）、模式匹配（可绕）、上分类器（每条多一次 LLM 调用）。

2. **它提供的是 UX，不是安全。**

   真实价值是"防模型手滑"，不是"防攻击"。而防手滑有更便宜的解法：git 可回滚、截断防撑爆、`max_rounds` 防死循环、`edit` 的精确匹配防改错地方。

3. **可逆性不对称。**

   | | 选 B，以后需要 A | 选 A，以后发现是摆设 |
   |---|---|---|
   | 代价 | 加一个 `before_tool` 钩子，约 100 行 | 删 800 行 + 改 loop + 拆 UI 耦合 |
   | 工具要不要改 | 不用 | 不用，但前面白写 |

**推翻条件**：同时满足三条时重做——(1) 有 UI 让用户看每个弹窗，(2) 产品发给别人用、碰别人的文件，(3) 用户是外行，不能靠 git diff 判断改动。

---

## D2. 权限跟 workspace 绑还是跟 tool 绑

**背景**：在设计判定引擎时，需要决定"权限配置归属于谁"。

**结论**：都不是单边绑定。**权限是三元关系 `(工具, 参数, 工作区)`**，但配置归属 workspace、规则键控 tool。

| 问题 | 答案 |
|---|---|
| 配置存在哪、归谁所有 | **工作区**（信任是项目级的） |
| 规则按什么键查找 | **工具**（+ 参数模式） |
| 判定输入是什么 | 三者：工具名、参数、工作区根 |

**理由**

- 不能绑在 tool 上：工具是能力声明，不是政策。工具作者不该决定"允不允许"，否则第三方/MCP 工具没法收紧。
- 不能只绑在 workspace 上：workspace 只知道范围，不知道这个调用想干什么。`write_file` 写到 `src/app.py` 和写到 `.env`，都在工作区内，结论必须相反。
- policy 必须在**构造时**绑定 root，不能每次调用传。规则里的 `.env`、`src/**` 都是相对 root 的；允许每次传不同的 root 等于留了个绕过口。

**这条结论在 D1 之后依然成立**——它解释的正是"为什么路径检查在工具参数层对 bash 无效"。三元关系里"参数"这一维对 shell 是不可见的。

---

## D3. 工具能力怎么声明

**背景**：auto 模式需要区分"只读"和"会改东西"。最初是在配置里列工具名（`mutating_tools` / `edit_tools`）。

**选项**

| 方案 | 能力写在哪 | 对第三方工具 | 漂移风险 |
|---|---|---|---|
| A | 内联到 `ToolSpec` 字段 | ❌ 设不到 | 低 |
| B | 独立值对象 + 注册表 | ✅ | 低 |
| C | 装饰器注册 | ✅ | 最低 |
| D | 解析器协议（Protocol） | ✅ | 低 |
| E | 类继承（`ReadOnlyTool`） | ❌ | 中 |
| F | 外部 YAML 清单 | 部分 | **高** |

**结论**：B 的骨架 + D 的接口——`ToolCapability` 值对象 + `CapabilityResolver` 函数类型。**但最终随 D1 一起删除了。**

**理由（当时）**

- A 的决定性缺陷：MCP 工具的 `ToolSpec` 是运行时发现的，你根本构造不到它，字段加了也用不上。
- 枚举 `read / write / execute` 比 `mutating: bool` 好：`write_file` 和 `bash` 都是"会改东西"，但一个被路径约束、一个为所欲为，不能同结论。
- `trusted` 是来源标记：MCP 声明自己是只读是**声称**，不是事实，必须降级成 `UNKNOWN`。

**为什么最后删掉**：D1 决定不做判定引擎后，没有任何代码消费"能力"这个字段。留着一个没人读的字段只会让人以为系统在做检查。**能力声明的价值完全依附于判定引擎存在。**

**如果 D1 被推翻**，这段设计可以直接复活，代码在 git 历史里。

---

## D4. bash-only 还是结构化工具

**背景**：既然 bash 能做一切（`cat`、`ls`、`sed`、`rm`），为什么还要单独做 `read` / `write` / `edit`？

**选项**

| 方案 | 内容 |
|---|---|
| A | 只有 bash |
| B | 结构化工具 + bash |

**结论**：B。

**理由（与安全无关）**

| 操作 | bash 做得怎么样 | 结论 |
|---|---|---|
| 读文件 | `cat` 不截断、没 offset、没图片支持 | 做成工具 |
| 改文件 | `sed -i` 在 macOS/Linux 语法不同 | 做成工具 |
| 写文件 | `cat > f <<EOF` 转义地狱 | 做成工具 |
| 列目录 | `ls` 输出格式随平台变，要解析 | 有 bash 就不做 |
| 搜索 | `grep` / `rg` 很好用 | 有 bash 就不做 |

**关键洞察（来自 Pi）**：`coding` 预设里**没有** grep/find/ls，因为 bash 覆盖了；`read_only` 预设里**必须有**，因为 bash 被拿掉了。

```
有 bash  → read + write + edit（bash 做不好的三个）
没 bash  → read + grep + find + ls（顶替 bash 的探索能力）
```

判断标准只有一条：**bash 覆盖不了的，才做成工具。**

**推翻条件**：没有。这条和权限无关，是纯粹的工程质量。

---

## D5. 安全边界放在哪

**背景**：D1 删掉了判定引擎，但"agent 能 `rm -rf ~`"这个事实没变。

**选项**

| 方案 | 强度 | 成本 |
|---|---|---|
| A | 进程内参数检查（路径白名单） | 假的安全 | 低 |
| B | 内核沙箱（Seatbelt / bwrap） | 真 | 中 |
| C | 容器 / VM | 最强 | 高（一次性） |
| D | 什么都不做 | 无 | 零 |

**结论**：**B 优先，C 兜底，明确拒绝 A。**

**理由**

1. **A 对 bash 无效。** `cat $(echo L2V0Yy9wYXNzd2Q= | base64 -d)`、`cat < <(...)`——shell 字符串里提取不出可靠路径。做了只会给人"有保护"的错觉，反而危险。
2. **B 对 bash 有效。** 沙箱是**进程级**的，bash 也被包在里面。这是唯一能在保留 bash 的同时约束它的办法。
3. **C 是最强但最重。** 单机开发用 B 就够；跑不可信代码用 C。

**参考证据**

- Pi：明确不做沙箱，"the Pi coding agent intentionally does not have a sandbox"，把责任推给容器。
- Claude Code：沙箱可选，默认不强制。
- DSH：**默认 `read-only`，内核级强制**，bash 和文件操作共用一套策略。

**结论**：抄 DSH 的结构，但分阶段实现。P0 先不做沙箱（靠 git + 人工 review），P1 留接缝，P2 实现 macOS 后端。

---

## D6. 沙箱接缝怎么设计

**背景**：DSH 的 `fs-local` 和 `fs-sandbox` 是两个后端，同一套工具不变。

**结论**：`Workspace` 持有 `FileBackend`，`bash` 接受 `CommandRunner`。

```python
class FileBackend(Protocol):
    def read(self, path: Path) -> str: ...
    def write(self, path: Path, text: str) -> None: ...

class LocalBackend:        # 直接读写
class ConfinedBackend:     # 读放行，写受策略约束

class CommandRunner(Protocol):
    def run(self, argv, *, timeout=None, cwd=None) -> CommandResult: ...
    # CommandResult(output, exit_code, timed_out, truncated)
    # 非零退出是正常输出，不是异常

class LocalRunner:         # subprocess.Popen，不包装
class SeatbeltRunner:      # sandbox-exec 包装 argv（macOS）
class BwrapRunner:         # bwrap 包装 argv（Linux，未实现）
```

**关键点**

- **只有写受控，读放行。** DSH 的 `fs-sandbox` 明确写 "fences every mutation ... while reads pass through"。`read-only` 模式也是这个语义：禁止写，不禁止读。
- **沙箱策略是数据，不是行为。** `SandboxPolicy(mode, root, enforcement)` 可以序列化、可以进日志、可以传给模型。
- **换后端不改工具。** 这是整个接缝存在的意义。

---

## D7. 默认模式选哪个

**背景**：DSH 默认 `read-only`，因为它是发给很多人的产品。

**结论**：**默认 `workspace-write`**，`read-only` 留给不可信仓库。

**理由**

- 这是一个个人编码代理。默认 `read-only` 意味着装完什么都干不了，第一次用就要改配置。
- `workspace-write` 的爆炸半径已经被限制在项目目录内，配合 git 可回滚。
- 但**结构上仍然保留 `read-only` 作为一等公民**：打开别人的仓库时切过去。

**这是对 DSH 的刻意偏离**，记在这里以免以后被当成 bug。

---

## D8. 截断策略

**背景**：工具输出不受控会把上下文打爆。

**结论**：直接采用 Pi 的数字和文案。

```
DEFAULT_MAX_LINES = 2000
DEFAULT_MAX_BYTES = 50 * 1024     # 50KB
```

**三条铁律**

1. 不返回半行（tail 截断的最后一行例外）
2. 必须告诉模型被截断了，不能静默丢
3. **截断提示要可执行**：`[Showing lines 1-2000 of 48392. Use offset=2001 to continue.]`

**病态情况**：单行 200KB（压缩过的 JS）。按行截断无效，要给 bash 回退：

```
[Line 5 is 120KB, exceeds 50KB limit. Use bash: sed -n '5p' file.txt | head -c 51200]
```

**为什么抄而不是自己定**：这些数字是 Pi 在真实使用中调出来的，没有理由重新发明。而且它是唯一和权限无关、抄了立刻有收益的设计。

---

## D9. 要不要审批层

**背景**：DSH 有 `approval` 服务，`allowed-once` / `rejected` / `cancelled` / `unavailable`。

**结论**：**先不做，但接口按 `allowed-once` 设计。**

**理由**

- 没有 UI，审批弹窗无处可去。DSH 的做法是"没有 answerer 就 `unavailable` → 拒绝"，等价于全部禁止，那还不如不做。
- 但语义要定死：**只有一次性授予，没有"以后都允许"。** 一次点击不应该变成永久的策略变更。
- fail closed：answerer 缺失、抛错、返回不合规 → 一律当拒绝。

**推翻条件**：有了 UI 之后。届时在 `loop.dispatch()` 里插一个钩子即可。

---

## D10. Workspace 要不要保留

**背景**：Pi 根本没有 Workspace 对象，`cwd` 直接烧进每个工具的工厂函数（`createReadTool(cwd)`）。

**结论**：保留，但**只做路径解析和配置，不做任何判断**。

**理由**

- 有 `state_dir`、`ignore`、`encoding`、大小上限这些配置需要统一管理。
- 但**不能给它任何"边界"职责**——上一版的 `PathScope` 就是这么来的，然后发现对 bash 完全无效。

**边界**：Workspace 负责"路径是什么"，不负责"能不能碰"。

---

## D11. 沙箱放在进程级还是会话级

**背景**：确认要做沙箱之后，有一个更前置的问题——**沙箱包住谁？**

**选项**

| 方案 | 内容 | 强制强度 | 粒度 |
|---|---|---|---|
| A | 整个 agent 进程进沙箱（`sandbox-exec python -m evateam`） | 硬 | 进程级，**启动后锁死** |
| B | 只有子进程进沙箱，文件工具走进程内检查 | bash 硬 / 文件工具软 | **每 session 可切** |

**结论**：**B**。需求是每个 session 能独立切模式，A 做不到。

**理由**

- A 只需一行 launcher，全局生效，没有软栅栏，比 B 简单一个数量级。
- 但进程起来之后，**macOS 换不了沙箱**。要切模式只能重启进程。
- 多 session、多 workspace 的场景下，A 直接出局。

**接受了的代价**

| 路径 | 强制方式 | 强度 |
|---|---|---|
| `bash` | 内核（Seatbelt） | **硬** |
| 文件工具 | 进程内路径检查 | **软** |

这个不对称必须写进文档、日志和错误信息，否则一定有人以为文件工具也有内核级保护。

**为什么软栅栏仍然成立**：文件工具的输入是**类型化的 `path` 参数**，不是 shell 字符串。判断 `/etc/passwd` 在不在 root 下是确定性的——模型伪造不了。而对 `cat $(echo ... | base64 -d)` 做路径检查才是假的。

**由此产生的纪律**：工具里不允许出现裸的 `open()`，所有写入必须过 `backend`。软栅栏的强度完全取决于这条。

**推翻条件**：如果需要文件工具也硬强制，唯一干净的办法是每 session 起一个受约束的 worker 子进程、文件操作走 IPC、切模式时重启 worker。DSH 没这么做，除非有明确需求不要提前做。

---

## D12. 既然有 bash，为什么还手写 FileBackend

**背景**：`bash` 已经在沙箱里了，文件工具却要在 Python 里再实现一遍读写和路径检查——是不是重复劳动？

**结论**：**保留文件工具，也保留 backend 接缝。** 但两个理由要分清。

**理由一：和沙箱无关，是工程质量**

| 维度 | `cat` | `read` |
|---|---|---|
| 性能 | fork 一个进程 ~5ms | 直接读 ~0.1ms |
| 行边界 | `cat \| head -c 51200` 给你半个行 | 知道行边界，续读提示才能给 `offset` |
| 文件名 | 空格、换行、引号要转义 | 参数直传 |
| 二进制 | base64 往返 | 直接返回 bytes |
| 编码 | 依赖 locale | 显式 `encoding` |
| 图片 | 做不了 | MIME 检测返回 image block |

`edit` 更明显：精确替换必须**读全文 → 定位 → 写回**。用 bash 做就是自己拼 `sed -i`，而它在 macOS 和 Linux 上语法都不同。

**理由二：backend 接缝现在真的有两个实现**

之前只有 `LocalBackend`，那时抽 Protocol 是过度抽象——一个实现不该先定接口。引入 B 方案后变成：

| 实现 | 用途 |
|---|---|
| `LocalBackend` | `danger-full-access`、测试 |
| `ConfinedBackend` | `read-only` / `workspace-write` |
| `FakeBackend` | 测试工具逻辑，不碰磁盘 |

**判断标准**：只有一个实现就先直接调 `Path`，等第二个实现出现再抽。这次是第二个实现真的来了。

**顺带记住**：全走 bash 在安全上是成立的（单一强制点），在工程质量上不成立。反过来，加文件工具在体验上是成立的，但引入了软栅栏。两者都要，就得承认这个代价。

---

## 一句话总结

> **bash 靠内核拦，文件工具靠代码拦。** 前者是边界，后者是纪律；两者消费同一个 policy，才不会互相打架。
