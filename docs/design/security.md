# 安全

**每个 session 有自己的模式，可以在运行中切换。** 这意味着不能把整个进程塞进沙箱（进程起来后换不了），只能走"两条强制路径"。

代价是：**两条路径的强度不一样，必须明确标注。**

## 两条强制路径

```
bash    → CommandRunner → SeatbeltRunner → sandbox-exec → 子进程     [硬]
文件工具 → Workspace → ConfinedBackend → 路径检查 → Path.write       [软]
```

| 路径 | 强制方式 | 强度 | 谁在拦 |
|---|---|---|---|
| `bash` | 内核（Seatbelt / bwrap） | **硬** | 操作系统 |
| `write` / `edit` / `apply_patch` / `delete` / `move` | 进程内路径检查 | **软** | 自己的代码 |

**为什么不一样**：`sandbox-exec` 只能包住它启动的进程。agent 进程自己 `open()` 文件，内核不会管。

**这个不对称必须写进文档和日志**，否则会有人以为文件工具也有内核级保护。

## 软栅栏为什么仍然成立

因为输入是**类型化参数**，不是 shell 字符串：

| 输入 | 检查是否可靠 |
|---|---|
| `write(path="/etc/passwd")` | ✅ 可靠。`/etc/passwd` 就是个字符串，判断它在不在 root 下是确定性的 |
| `bash("cat $(echo ... \| base64 -d)")` | ❌ 不可靠。解析不出真实路径 |

模型只能通过工具影响系统，而文件工具的参数没法伪造。**软栅栏对"模型犯错"和"模型被注入后调工具"都够用。**

它防不住的只有一种情况：**你自己的代码有 bug**（某个工具忘了走 backend）。所以纪律是——**工具里不允许出现裸的 `open()`**。

## SandboxPolicy

策略是数据，可以序列化、进日志、传给模型。

```python
type SandboxMode = Literal[
    "read-only",           # 禁止一切写
    "workspace-write",     # 只能写 root、额外目录、临时目录
    "danger-full-access",  # 不限制
]

class SandboxPolicy(BaseModel):
    mode: SandboxMode = "workspace-write"
    root: Path                              # workspace-write 的边界
    extra_writable: tuple[Path, ...] = ()   # 额外可写目录
```

**每个 session 一份，可以运行中替换**（`session.set_sandbox_mode(...)`）。

| mode | bash | 文件工具 |
|---|---|---|
| `read-only` | Seatbelt 拒绝写 | 拒绝所有 mutation |
| `workspace-write` | 只能写 root / 额外目录 / `/tmp` | 同左 |
| `danger-full-access` | 直接跑原始 argv | 不做检查 |

## 两条路径必须用同一个 policy

这是最容易出 bug 的地方：如果 bash 按 root A 限制，文件工具按 root B 限制，就会出现"bash 写不进去但 write 能写进去"的漏洞。

**解析只做一次，两条路径消费同一个对象。**

```python
policy = session.sandbox_policy()          # 解析一次
runner = SeatbeltRunner(policy)            # bash 用
backend = ConfinedBackend(policy)          # 文件工具用
```

## 软栅栏的算法

```python
def check(target: Path, policy: SandboxPolicy) -> None:
    if policy.mode == "danger-full-access":
        return

    if policy.mode == "read-only":
        raise PermissionDenied(target, policy.mode)

    # 关键：在检查的这一刻重新 canonicalize
    real = canonicalize(target)
    roots = [policy.root, *policy.extra_writable, tempfile.gettempdir()]
    if not any(real.is_relative_to(canonicalize(r)) for r in roots):
        raise PermissionDenied(target, policy.mode)
```

### 三个必须做对的细节

**1. 检查时重新 canonicalize，不要复用工具解析的路径。**

工具拿到参数后先 `resolve()` 一次得到目标路径，然后可能过了几毫秒才真正写入。这中间如果有人把某个父目录换成软链，检查就失效了。

DSH 的做法：**每次 mutation 前重新 realpath 最深已存在的祖先**。抄。

**2. `move` 要在产生任何效果前检查两端。**

源和目标都检查通过才动手，否则可能出现"删了源但目标被拒"的半完成状态。

**3. 每次调用都检查，不缓存。**

缓存"这个目录上次检查过了"会被软链替换击穿。

## 内核那一半

### SeatbeltRunner（macOS）

```python
class SeatbeltRunner:
    def run(self, argv, *, timeout, cwd):
        return subprocess.run(
            ["sandbox-exec", "-p", self._profile(), *argv],
            timeout=timeout, cwd=cwd, ...
        )
```

profile：

```scheme
(version 1)
(deny default)
(allow process-exec)
(allow process-fork)
(allow file-read*)
(allow file-write* (subpath "/path/to/workspace"))
(allow file-write* (subpath "/private/tmp"))
(allow file-write-data (literal "/dev/null"))
```

**注意**：`sandbox-exec` 被 Apple 标记为 deprecated，但一直在用。文档里要写清楚这是"可用但不保证永远在"。

### 为什么 bash 值得这一层

因为 bash 是**唯一能让模型执行任意代码**的入口。文件工具的参数是类型化的，bash 的是任意字符串。

没有这一层，模型一句 `rm -rf ~` 就出去了；有了这一层，内核直接拒绝。

## enforcement 要诚实

```python
class Enforcement(BaseModel):
    bash: Literal["kernel", "none"]
    files: Literal["in_process", "none"]
```

如果跑在不支持沙箱的平台上（Linux 没装 bwrap、Windows 没有 ACL 后端），`bash` 就是 `none`，**必须如实报告**，不能默认 `kernel`。

要求绝对边界的调用方应该拒绝 `files: "in_process"`。

## 能防 / 不能防

| | 状态 |
|---|---|
| `bash` 写 workspace 外 | ✅ 内核拒绝 |
| `bash` `rm -rf ~` | ✅ 同上 |
| `write` 传 `../../etc/passwd` | ✅ 软栅栏拒绝 |
| `write` 通过软链逃逸 | ✅ 检查时重新 canonicalize |
| 模型读 `.env` 并发出去 | ❌ 读不受限（`read-only` 也只禁写） |
| 模型 `git push --force` | ❌ 网络不在 mode 范围内 |
| 恶意仓库的 `AGENTS.md` 注入 | ❌ 不防 |
| **某个工具忘了走 backend** | ❌ 软栅栏被绕过（靠 code review） |
| 模型误改一个文件 | ✅ `edit` 精确匹配 + git 可回滚 |
| 上下文被撑爆 | ✅ 截断 |
| 无限循环烧钱 | ✅ `max_rounds` |

## 想更硬怎么办

如果哪天需要文件工具也硬强制，唯一干净的办法是：

**每个 session 起一个受沙箱约束的 worker 子进程，文件操作走 IPC。** 切模式 = 重启 worker。

代价是 IPC 层和 worker 生命周期管理。DSH 没这么做，选择了软栅栏。**除非有明确需求，不要提前做。**

## 模块布局

两个文件，职责严格分开：**一个只管判定，一个只管启动进程。**

```
src/runtime/worksapce/
├── security.py          # 策略数据 + 判定纯函数
└── sandbox_backend.py   # 进程包装：把 argv 塞进 sandbox-exec
```

### `security.py` —— 策略与判定

**不允许 import `subprocess`。** 它要能在任何环境裸导入、裸测试，不做任何系统调用。

#### `SandboxPolicy`

```python
class SandboxPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: SandboxMode = "workspace-write"
    root: Path
    extra_writable: tuple[Path, ...] = ()
    allow_temp: bool = True
```

| 字段 | 说明 |
|---|---|
| `mode` | 见上文三种模式 |
| `root` | 工作区根，**必须绝对路径** |
| `extra_writable` | 额外可写目录，**每项必须绝对**。git worktree 的 `.git` 在 root 外，不给这个连 `git commit` 都过不去 |
| `allow_temp` | 是否允许写 `/tmp`。关掉是最严格的配置 |

**`frozen=True` 不是洁癖**：切模式必须**替换对象**，不能改字段。否则并发工具调用会看到改了一半的策略。

校验两条：`root` 和 `extra_writable` 的每一项都必须是绝对路径。相对路径会随进程 cwd 变化，是最难查的一类 bug。

#### `canonicalize(path) -> Path`

```python
def canonicalize(path: Path) -> Path:
    """realpath 最深已存在的祖先，再拼回不存在的尾巴。"""
```

`Path.resolve()` 对不存在的路径也能工作（解析已有前缀，保留尾部），直接用它。

**关键：必须在检查的那一刻调用，不能复用工具解析好的路径。** 工具 `resolve()` 之后到真正写入之间可能过了几毫秒，中间软链被换掉，检查就失效了。

#### `check_mutation(target, policy) -> None`

```python
def check_mutation(target: Path, policy: SandboxPolicy) -> None:
    if policy.mode == "full-access":
        return
    if policy.mode == "read-only":
        raise PermissionDenied(target, policy.mode)
    real = canonicalize(target)
    if not any(real.is_relative_to(r) for r in policy.writable_roots()):
        raise PermissionDenied(target, policy.mode)
```

#### `writable_roots() -> tuple[Path, ...]`

返回 `root` + `extra_writable` + 临时目录（当 `allow_temp`），**每一项都要 canonicalize**。

临时目录要同时包含 `tempfile.gettempdir()` **和 `/tmp`**：macOS 上前者是 `/var/folders/.../T`，和 `/tmp` 不是一个地方，而工具两个都会写。

不规范化的话，`root` 是软链时（`/tmp` → `/private/tmp`）`is_relative_to` 永远 False，所有写入都被误拒。

#### `PermissionDenied`

```python
class PermissionDenied(ToolError):
    mode: SandboxMode
    target: Path
```

**继承 `ToolError`**，loop 不用特判——软栅栏拒绝和工具报错走同一条路径，模型收到的都是 `is_error` 结果。

消息和 bash 的内核拒绝保持同一格式：

```
[sandbox: file access denied under workspace-write mode]
```

### `sandbox_backend.py` —— 进程包装

```python
class CommandRunner(Protocol):
    def run(self, argv, *, timeout=None, cwd=None) -> CommandResult: ...

@dataclass(frozen=True)
class CommandResult:
    output: str          # stdout + stderr 合并
    exit_code: int
    timed_out: bool
    truncated: bool

class LocalRunner:      # subprocess.Popen，不包装
class SeatbeltRunner:   # sandbox-exec -p <profile> <argv...>（macOS）
```

**返回 `CommandResult` 而不是抛异常**：非零退出是正常输出（`grep` 没匹配到返回 1、`git diff --exit-code` 有改动返回 1），当成异常会让模型去重试已经成功的操作。

`bash` 工具只依赖 `CommandRunner` 协议，换 runner 就换了执行方式，工具代码不动。

## 四个容易写错的点

**① `read` 不检查。** `read-only` 的语义是"禁止写"，不是"禁止读"。`check_mutation` 只在 write / edit / delete / move 里调。

**② `move` 要在产生任何效果前检查两端。** 先确认源和目标都通过，再动手。否则会出现"删了源但目标被拒"的半完成状态。

**③ TOCTOU 是真实存在的，接受它但要标注。**

```
resolve() → 检查通过 → ...几毫秒... → open()
                          ↑
                    这里软链可能被换掉
```

彻底解决要 `os.open(..., O_NOFOLLOW)` 逐级 `openat`，太重。实际做法是**把窗口压到最小**（检查完立刻 open），并在注释里写明这不是原子操作。

**④ `writable_roots()` 必须 canonicalize。** 见上。

## 命名建议

`SandboxMode` 里那个最危险的值，DSH 叫 `danger-full-access`。

多出来的 `danger-` 不是啰嗦——**配置里看到这个词会让人停顿一下**。已经写成 `full-access` 也没关系，保持一致即可，但值得考虑。

## 验收

```python
p = SandboxPolicy(root=Path("/ws"), mode="workspace-write")

check_mutation(Path("/ws/a.txt"), p)              # 通过
check_mutation(Path("/ws/../etc/passwd"), p)      # PermissionDenied
check_mutation(Path("/tmp/x"), p)                 # 通过（allow_temp）
check_mutation(Path("/etc/x"), p)                 # PermissionDenied
```

外加三条：

- [ ] `SandboxPolicy(root=Path("rel"))` 构造失败
- [ ] `ln -s /etc /ws/escape` 之后 `check_mutation(Path("/ws/escape/passwd"))` 拒绝
- [ ] `mode="read-only"` 时任何路径都拒绝；`mode="full-access"` 时任何路径都通过

第二条最能验证 `canonicalize` 写对了没有。

## 一句话

> 内核拦 bash，代码拦文件工具。前者靠操作系统，后者靠"工具里没有裸 `open()`"这条纪律。
