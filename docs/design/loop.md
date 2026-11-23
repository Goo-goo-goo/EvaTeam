# Loop

编排层。**没有判定环节**——沙箱在工具下面，审批还没做。

## 主干

```
transcript = [SystemMessage(...), UserMessage(...)]
rounds = 0

while rounds < max_rounds:
    round_ = Round.start(transcript, tools=toolset.specs(), index=rounds)
    round_.response = await provider.complete(round_)

    if not round_.tool_calls:
        break

    results = []
    for call in round_.tool_calls:
        results.append(await dispatch(call))

    round_.record_results(ToolMessage(content=results))
    round_.finish()
    transcript.extend(round_.to_messages())
    rounds += 1
```

`dispatch(call)`：

```
tool = toolset.get(call.name)
tool is None  → 错误结果（"unknown tool"）

# 审批接缝（现在不挂，见下）
# outcome = await approval.request(...)
# if outcome != "allowed-once": return denied_result(call)

try:    tool.handler(**call.arguments)
except ToolError:            转 is_error 结果
except PermissionDenied:     转 is_error 结果（沙箱拒绝）
except Exception:            记堆栈 + 转 is_error 结果
```

就这些。

## 四个要注意的点

### 1. 未知工具不能崩

模型可能幻觉出不存在的工具名，也可能调了被预设过滤掉的工具（`read_only` 下调 `bash`）。

**返回错误结果让模型看到"不可用"**，不要抛异常中断整轮。

### 2. 一个工具失败不终止整轮

同一轮 3 个调用，第 2 个失败，第 1、3 个照常执行。失败的那个以 `is_error=True` 回填，模型自己改方案。

这就是 `ToolError` 被设计成"结果"而不是"异常"的原因。

### 3. 并发只在执行这一层

- 同一轮的多个调用可以并发执行
- `record_results` 会校验"结果必须对应本轮调用且不重复"，所以并发执行完要**一次性回填**
- **同一文件的写操作要串行**（Pi 用 `file-mutation-queue` 解决），否则两个 `edit` 并发会互相覆盖

### 4. 终止条件三重保险

```
stop_reason != "tool_use"      # 模型自己停了
没有 pending tool calls        # 没有要执行的
rounds >= max_rounds           # 兜底
```

少了最后一条，一个写错的路径就能让模型无限重试烧钱。

## 审批接缝（预留，不实现）

按 DSH 的语义设计，**只有一次性授予**：

```python
type ApprovalOutcome = Literal["allowed_once", "rejected", "cancelled", "unavailable"]

class ApprovalService(Protocol):
    async def request(self, call: ToolCallBlock, reason: str) -> ApprovalOutcome: ...
```

三条规则：

1. **`allowed_once` 是唯一的授予形式。** 没有"以后都允许"——一次点击不该变成永久的策略变更。
2. **fail closed。** answerer 缺失、抛错、返回不合规 → 一律当 `unavailable` → 拒绝。
3. **触发点在沙箱拒绝之后**，不是每次调用之前。DSH 的 escalation 就是这么设计的：先让沙箱拦，拦下来再问人。

现在没有 UI，所以不挂。等有了 UI，在 `dispatch` 里插几行就行。

## 和 Round 的关系

`Round` 已经写好，用它，不要绕过：

- `Round.messages` 是**发给 provider 的快照**，不是 transcript 本体
- `record_results()` 通过赋值校验拦住三类错误：结果对应不存在的调用、同一个调用回两次、`response` 和 `error` 同时存在
- `round_.to_messages()` 返回本轮该追加的增量

## 错误处理矩阵

| 异常 | 出处 | 处理 |
|---|---|---|
| `ProviderError` | `provider.complete()` | `retryable` 则重试，否则 `round_.error = e` 结束 |
| `ToolError` | handler | 转 `is_error` 结果，不打断整轮 |
| `PermissionDenied` | 沙箱 / backend | 转 `is_error` 结果，提示"被沙箱拒绝" |
| 未知工具名 | `toolset.get()` 返回 None | 转错误结果 |
| `parse_error` | `ToolCallBlock` | 不执行，转错误结果 |
| 其他异常 | 任意 | 记堆栈，转错误结果 |

## 压缩的时机

在**每次 provider 调用之前**检查 token 预算，不是执行之后。属于 `RuntimeConfig.compression_config`，不要混进 loop 主干。

## 常见坑

1. **把 `tool_results` 一个个 append 进 transcript。** 用 `record_results` + `to_messages`。
2. **未知工具抛异常。** 模型幻觉一次整个会话就崩。
3. **没有 `max_rounds`。**
4. **同一文件并发写。**
5. **忘了 `round_.finish()`。** 时间戳不完整。

## 验收标准

- [ ] FakeProvider 返回一次 `read` 调用 → 执行 → 回填 → 第二轮给出文本 → 结束
- [ ] 调用不存在的工具 → 错误结果，会话继续
- [ ] `read_only` 工具集下调 `bash` → 错误结果
- [ ] 一轮里 3 个调用，中间一个抛 `ToolError`，另外两个仍执行
- [ ] `parse_error` 非空的调用不执行，整轮不中断
- [ ] 沙箱拒绝写操作 → 模型收到"被拒绝"的错误结果
- [ ] `max_rounds` 到达后退出并报错
