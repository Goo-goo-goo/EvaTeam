# Workspace

**路径解析层。它不判断，也不设防。**

cwd 的作用只有两个：**相对路径的基准**、**资源发现的位置**。

> The working folder controls resource discovery and the default location for tools,
> but it does not prevent commands from accessing other paths available to the process.

上一版在这里做过 `PathScope`（保护 `.env`、限制越界），后来发现对 `bash` 完全无效——一句 `cat /etc/passwd` 就出去了。**边界下沉到了 [Sandbox](security.md)。**

## 结构

```
Workspace
├── config: WorkspaceConfig      # 数据
├── backend: FileBackend         # 接缝 ← 沙箱从这里进
└── 方法：resolve / read / write / list / glob / state_path
```

## 后端接缝

这是抄 DSH 的核心设计：**工具不感知沙箱，只跟 backend 打交道。**

```python
class FileBackend(Protocol):
    def read(self, path: Path) -> str: ...
    def write(self, path: Path, text: str) -> None: ...
    def exists(self, path: Path) -> bool: ...
    def list_dir(self, path: Path) -> list[str]: ...


class LocalBackend:
    """直接读写宿主文件系统。danger-full-access 时用，测试里也用它。"""


class ConfinedBackend:
    """读放行，写受 SandboxPolicy 约束（见 security.md 的软栅栏）。"""
```

四个要点：

1. **只有写受控，读放行。** `read-only` 的语义是"禁止写"，不是"禁止读"。
2. **一个 backend 内部按 mode 分派**，不要为每个 mode 做一个 backend——切模式时换 backend 会让正在跑的工具拿错对象。
3. **工具代码一行都不用改。** 换 backend 就换了约束方式。
4. **P0 只用 `LocalBackend`。** 但接缝现在就留，因为 P2 的 `ConfinedBackend` 要挂进来。

### 为什么这个 Protocol 是必要的（而不是过度抽象）

因为它**真的有两个实现**，而且以后会有第三个（测试用的 fake）：

| 实现 | 什么时候用 |
|---|---|
| `LocalBackend` | `danger-full-access`、单元测试 |
| `ConfinedBackend` | `read-only` / `workspace-write` |
| `FakeBackend` | 测试工具逻辑，不碰磁盘 |

如果只有一个实现，就不该抽接口——先直接调 `Path`，等第二个实现出现再抽。


## 配置

`src/runtime/worksapce/config.py`

> 目录名 `worksapce` 拼错了，建议改成 `workspace`。

| 字段 | 类型 | 说明 |
|---|---|---|
| `workspace_type` | `Literal["local"]` | 后端类型 |
| `root` | `Path` | 绝对路径 |
| `state_dir` | `Path` | 运行时目录，相对 root |
| `ignore` | `list[str]` | 输出过滤，**不是访问控制** |
| `encoding` | `str` | 读写编码 |
| `max_read_bytes` | `int` | 单文件读取上限（实际截断交给 `truncate.py`） |

**只做字符串校验，不碰磁盘。** 配置要能在测试里裸构造。

## 方法

```python
class Workspace:
    root: Path
    config: WorkspaceConfig
    backend: FileBackend

    def resolve(self, raw: str) -> Path          # 唯一入口
    def display(self, path: Path) -> str         # 绝对路径 → 相对显示
    def read_text(self, raw: str) -> str
    def write_text(self, raw: str, text: str) -> None
    def list_dir(self, raw: str) -> list[str]
    def glob(self, pattern: str) -> list[Path]
    def state_path(self, *parts: str) -> Path
```

### `resolve` 是唯一入口

工具代码里不允许出现裸的 `open()` 或 `Path()`。

```
"a.txt"       → /ws/a.txt
"../x"        → /x          ← 不报错，越界不是它的职责
"~/notes"     → /Users/你/notes
"link/passwd" → /etc/passwd ← 软链被解开
```

**只做规范化，不判断范围。** 没有 `contains` 拒绝、没有 `ensure_inside`。想限制就换 backend。

### macOS 路径变体回退（抄 Pi）

| 场景 | 问题 | 处理 |
|---|---|---|
| 截图文件名 | `Screen Shot ... 10.00.00 AM.png` 里是**窄不换行空格**（U+202F） | 替换后重试 |
| 法语截图 | `Capture d'écran` 用**弯引号**（U+2019），用户打的是直引号 | 替换后重试 |
| 文件名编码 | macOS 存 **NFD**，用户输入常是 NFC | `normalize("NFD")` 后重试 |

顺序：原样 → 窄空格 → NFD → 弯引号 → NFD+弯引号。都失败才报"文件不存在"。

这几行能省掉大量"文件明明在那儿但读不到"的困惑。

### `read_text` / `write_text`

- 超 `max_read_bytes`：**不在 Workspace 里截断**。截断统一放 `truncate.py`，因为 bash 输出也要用同一套。
- `write_text` 自动建父目录（`parents=True, exist_ok=True`）。

### `state_path(*parts)`

```
state_path("logs", "run.json") → /ws/.evateam/logs/run.json
```

运行时产生的文件放这里，不污染工作区，默认在 `ignore` 里。**只拼路径，不建目录。**

### `ignore` 的真实含义

工具"不列出来"，仅此而已。

匹配：相对路径命中、文件名命中、**任意一级父目录名**命中。一条 `node_modules` 覆盖任意深度。

默认：`.git` `.hg` `.svn` `.evateam` `node_modules` `.venv` `venv` `__pycache__` `*.pyc` `dist` `build` `target`

**不影响 `read_text`。** 被忽略的文件照样能读——忽略只是"列表里不显示"，不是"禁止访问"。这一点要写进代码注释，否则以后一定有人把它当权限用。

## 常见坑

1. **以为 cwd 能限制访问。** 不能，bash 一行就出去。
2. **在 Workspace 里做权限判断。** 上一版的 `PathScope` 就这么来的。
3. **在 Workspace 里截断。** 截断要和 bash 输出共用一套。
4. **不解析软链就拼路径。** `ws/escape -> /etc` 会让路径看起来在工作区内。

## 验收标准

- [ ] `resolve("../../etc/passwd")` 返回 root 外的绝对路径，不抛错
- [ ] 软链指向 root 外时，`resolve` 后是真实目标路径
- [ ] `write_text` 自动创建多级父目录
- [ ] `list_dir` 过滤 ignored，但 `read_text` 仍能读 ignored 文件
- [ ] macOS 窄空格 / 弯引号 / NFD 三种变体都能读到
- [ ] 换 `ConfinedBackend` + `read-only` 后所有写操作抛错，读正常
