"""Program-wide defaults.

Plain module constants rather than a settings model: these are the values a
developer edits between a run and the next one, not something a user changes
while a program is running. Read them as ``config.runtime.MAX_CHILD_AGENTS`` --
one namespace, so no import name can collide with the ``runtime`` package.
"""

# -- child agents ---------------------------------------------------------- #

ENABLE_CHILD_AGENTS = True
MAX_CHILD_AGENTS = 5
MAX_CONCURRENT_CHILDREN = 3
CHILD_TIMEOUT_SECONDS = 600

# -- context compaction ---------------------------------------------------- #

#: The model's input window in tokens. ``None`` means "no model chosen yet", in
#: which case compaction stays off rather than guessing a window.
CONTEXT_BUDGET_TOKENS: int | None = None

#: Start compacting at this share of the window.
COMPRESSION_THRESHOLD_RATIO = 0.8

#: Keep this share of the window verbatim when a summary pass runs.
COMPRESSION_RETAIN_RATIO = 0.16

#: At this share, skip the free stages and summarise directly. Pruning a result
#: that a summary is about to swallow only costs a disk write.
COMPRESSION_EMERGENCY_RATIO = 0.95

#: Newest turns the trajectory collapse never touches.
COMPRESSION_KEEP_TURNS = 3

#: Size one oversized tool result is cut down to before any summarising.
COMPRESSION_PRUNE_TOKENS = 1000

#: Summary attempts before giving up on reaching the threshold.
COMPRESSION_RETRIES = 1

# -- user settings ------------------------------------------------------ #

MAX_ROUNDS = 50