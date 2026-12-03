# Tools

## 核心原则

> **bash 覆盖不了的，才做成工具。**

| 操作 | bash 做得怎么样 | 结论 |
|---|---|---|
| 读文件 | `cat` 不截断、没 offset、没图片支持 | **做成工具** |
| 改文件 | `sed -i` 在 macOS/Linux 语法不同 | **做成工具** |
| 写文件 | `cat > f <<EOF` 转义地狱 | **做成工具** |
| 列目录 | `ls` 输出格式随平台变，要解析 | 有 bash 就不做 |
| 搜索 | `grep` / `rg` 很好用 | 有 bash 就不做 |

## 工具集预设

工具集在**启动时**确定，运行中不变。这是唯一的"能力控制"手段。

| 预设 | 工具 | 场景 |
|---|---|---|
| `coding` | read, bash, edit, write | 默认 |
| `read_only` | read, grep, find, ls | 只读探索，**没有 bash** |
| `all` | 全部七个 | 需要时手动组 |

**对称关系**：

```
有 bash  → read + write + edit（bash 做不好的三个）
没 bash  → read + grep + find + ls（顶替 bash 的探索能力）
```

## 工具是工厂产出的

依赖在构造时注入，不在调用时传。抄 Pi 的 `createReadTool(cwd)` 模式。

```python
@dataclass(frozen=True)
class ToolContext:
    workspace: Workspace
    runner: CommandRunner        # ← 沙箱从这里进来

@dataclass(frozen=True)
class Tool:
    spec: ToolSpec                      # 给模型看的
    handler: Callable[..., str]         # 已经闭包了依赖

def read_tool(ctx: ToolContext) -> Tool: ...
def bash_tool(ctx: ToolContext) -> Tool: ...

def build_toolset(preset: str, ctx: ToolContext) -> ToolSet: ...
```

**好处**：`bash` 的沙箱依赖不污染 handler 签名，换 runner 就换了执行方式。

**没有 capability，没有 trusted，没有 allow/deny。** 工具集本身就是边界——不在集合里，模型根本看不到。

handler 约定：

- 返回字符串，进 `ToolResultBlock.content`
- 出错抛 `ToolError`（其他异常是 bug，loop 兜底但要记堆栈）
- 输出必须过 `truncate.py`

## 截断：这一节最重要

**所有工具输出都要过截断。** 上下文工程里收益最高的设计，而且和权限无关。

### 双上限

```
DEFAULT_MAX_LINES = 2000
DEFAULT_MAX_BYTES = 50 * 1024     # 50KB
```

两个上限**独立生效，谁先到算谁**。

### 三条铁律

1. **不返回半行**（tail 截断的最后一行例外）
2. **必须告诉模型被截断了**，不能静默丢内容
3. **截断提示要可执行**——告诉模型下一步怎么拿剩下的

### 结构化返回

```python
@dataclass
class Truncation:
    content: str
    truncated: bool
    truncated_by: Literal["lines", "bytes"] | None
    total_lines: int
    total_bytes: int
    output_lines: int
    output_bytes: int
    first_line_exceeds_limit: bool
```

挂到工具结果的 `details` 上，UI 可以显示"2000 / 48392 行"，loop 可以做统计。

### 续读提示

行数截断：

```
[Showing lines 1-2000 of 48392. Use offset=2001 to continue.]
```

字节截断：

```
[Showing lines 1-2000 of 48392 (50KB limit). Use offset=2001 to continue.]
```

### 病态情况：单行超限

压缩过的 JS 只有一行但 200KB，按行截断无效：

```
[Line 5 is 120KB, exceeds 50KB limit. Use bash: sed -n '5p' file.txt | head -c 51200]
```

这就是 `first_line_exceeds_limit` 的用途。

## 各工具要点

### `read`

| 参数 | 说明 |
|---|---|
| `path` | 相对或绝对 |
| `offset` | 起始行，**1-indexed** |
| `limit` | 最多读几行 |

- 支持图片（按 MIME 检测，返回 image block）
- `offset` 超出文件长度时报错，不返回空
- 默认**不加行号**（Pi 的选择）。加了能精确引用行号，但污染内容；用 `offset` 续读代替
- 必须过 `truncate_head`

### `write`

整文件写入。只用于新文件或完全重写——改几行用 `edit`。

自动创建父目录。

### `edit`

| 参数 | 说明 |
|---|---|
| `path` | 文件 |
| `edits[]` | `{oldText, newText}` 数组 |

四条约束：

1. `oldText` **必须精确匹配**
2. 同一文件多处修改用**一次调用带多个 `edits[]`**
3. 每个 `oldText` 匹配**原始文件**，不是前一个 edit 应用后的结果——不要写重叠或嵌套的编辑
4. `oldText` 尽量短，但要**在文件里唯一**

第 3 条最容易写错：两次编辑重叠时，第二个会匹配不到。

### `ls`

- 按字母排序，**目录名带 `/` 后缀**
- 包含 dotfiles
- 默认 500 条上限
- 过 ignore 过滤

### `grep`

| 参数 | 说明 |
|---|---|
| `pattern` | 正则或字面量 |
| `path` | 目录或单文件 |
| `glob` | 文件过滤，如 `**/*.ts` |
| `ignoreCase` / `literal` | 开关 |
| `context` | 前后各几行 |
| `limit` | 默认 100 条 |

单行输出最多 500 字符。

### `find`

按文件名模式查找，输出路径列表。

### `bash`

| 参数 | 说明 |
|---|---|
| `command` | 命令串 |
| `timeout` | 秒，**无默认超时** |

- **必须走 `CommandRunner`**，不要直接 `subprocess.run`——否则沙箱接不上
- 输出用累积器收集，边跑边可读
- 超时或中断时**杀进程树**，不是只杀父进程（否则 `npm run dev` 的子进程残留）
- 输出同样过截断

## 系统提示里的使用引导

每个工具带一句 guideline，和 spec 一起注入：

```
read:  "Use read to examine files instead of cat or sed."
write: "Use write only for new files or complete rewrites."
bash:  "Use bash for git, package managers, tests, and anything without a dedicated tool."
```

**这是引导，不是强制。** 模型仍然可以用 bash 做任何事——但用 `read` 能得到截断保护和续读提示。

## 常见坑

1. **`spec.parameters` 和 handler 实参对不上。** 写个测试拿 schema 的 `properties` 和函数签名对拍。
2. **某个工具忘了截断。** 统一在一处做。
3. **截断了但不告诉模型。** 模型会以为文件就这么长。
4. **bash 直接 `subprocess.run`。** 沙箱接不上，等于白做。
5. **只杀父进程。** 子进程变孤儿。
6. **`edit` 的 `oldText` 不唯一。** 匹配到第一处就改，改错地方。

## 验收标准

- [ ] 读 5000 行文件 → 2000 行 + `Use offset=2001 to continue.`
- [ ] 读单行 200KB 文件 → bash 回退提示，不是 200KB 内容
- [ ] 截断结果里有 `total_lines` / `output_lines`
- [ ] `edit` 两处不重叠的修改一次调用完成
- [ ] `edit` 重叠的 `oldText` 报错
- [ ] `ls` 目录带 `/` 后缀，排序稳定
- [ ] `bash` 超时后子进程全部消失
- [ ] `read_only` 预设的 `specs()` 里没有 `bash`
- [ ] 换 `SeatbeltRunner` 后 `bash` 行为改变，但工具代码没动
