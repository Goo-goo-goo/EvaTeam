"""上下文阶段的契约。

每个阶段都接收会话当前的 transcript（对话记录），返回会话接下来应当持有的
transcript。主循环会把返回值写回去，所以什么都没改的阶段只要原样返回入参就
行 —— 这是最常见的情况，也正是它让「空操作」的实现写起来足够廉价。

各阶段的固定执行时机：

==========================  ==============================================
``bootstrap``               会话首次打开时执行一次
``ingestBatch``             一轮的消息追加完毕之后
``afterTurn``               本轮结束之后 —— 压缩在这里进行
``prepareSubagentSpawn``    子会话启动之前
``onSubagentEnded``         子会话结束之后
``dispose``                 引擎关闭时执行，不是每个会话都会触发
==========================  ==============================================

为什么阶段返回新列表、而不是就地修改：``Message`` 对象会和任何对 transcript
做过快照的 :class:`~src.session.Round` 共享引用，就地改一条消息等于把那一轮
的历史也一起改写了。返回新列表才能保住快照。

压缩放在 ``afterTurn``、而不是模型调用之前，是因为只有这一刻，整轮内容 ——
助手回合和工具结果 —— 才都已经落在 transcript 里。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from contracts.chat import AssistantMessage, ContentBlock, Message
from plugins.tools.tool_hook import ToolHook

__all__ = ["ContextManager"]


class ContextManager(ABC):
    """挂钩到会话的生命周期上，每个钩子都返回下一份 transcript。"""
    def __init__(self,*args,**kwargs):
        pass

    @abstractmethod
    def bootstrap(  
        self, transcript: list[Message]
    ) -> list[Message]:
        """会话刚刚打开，可能是从存储中恢复出来的。"""

    @abstractmethod
    def ingestBatch(
        self, transcript: list[Message], content: list[ContentBlock]
    ) -> list[Message]:
        """把用户这一轮发来的内容并入对话，返回新的 transcript。

        "一批"指一次发送里的多项内容 —— 文字、图片、文件引用 —— 合成**一条**
        user 消息，而不是一条一项。agent 自己产生的 assistant/tool 消息不走这里，
        它们由 loop 从 Round 追加。
        """

    @abstractmethod
    def afterTurn(
        self, transcript: list[Message]
    ) -> list[Message]:
        """本轮已经结束。返回下一轮应当起始的那份 transcript。"""

    def prepareSubagentSpawn(
        self, transcript: list[Message]
    ) -> list[Message]:
        """子会话即将启动；返回它的初始 transcript。"""
        ...

    def onSubagentEnded(
        self, transcript: list[Message]
    ) -> list[Message]:
        """子会话已结束；返回父会话的 transcript。"""
        ...

    @property
    def tool_hook(self) -> ToolHook | None:
        """工具结果的上下文也属于上下文，所以由这里决定怎么收。

        返回 ``None`` 表示不干预：工具结果原样进入 transcript。
        """
        return None

    def beforeCompact(self, transcript: list[Message]) -> None:
        """压缩即将发生，这是压缩前的最后观察点。

        只观察，不返回：能改 transcript 就等于第二个压缩策略，会跟真正的那个
        打架。要备份、计数、通知，在这里做；要改内容，去实现 ``afterTurn``。
        """
        ...

    def beforeStop(self, message: AssistantMessage) -> AssistantMessage:
        """最终回复即将离开 loop，本轮的终点。

        返回要交出去的版本，所以可以改写——脱敏、补格式、加签名。默认原样放行。
        """
        return message

    def dispose(self, transcript: list[Message]) -> list[Message]:
        """引擎正在关闭。返回用于持久化的 transcript。

        不再接收 ``params``：到了这一步已经没有进行中的轮次，只剩下要交还
        的最终状态。
        """
        ...