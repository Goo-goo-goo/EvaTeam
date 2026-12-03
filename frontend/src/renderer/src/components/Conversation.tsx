import { useEffect, useRef, useState } from 'react'
import clsx from 'clsx'
import { useActiveThread, useApp, useT } from '../store'
import type { Thread, ThreadItem } from '../types'
import { basename, cjkLang, clockTime, formatDuration } from '../lib/format'
import { Icon } from './Icons'
import { Markdown } from './Markdown'
import { ToolSlip } from './ToolSlip'
import { Spinner } from 'glisse'

function Elapsed({ start }: { start?: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!start) return
    const timer = window.setInterval(() => setNow(Date.now()), 500)
    return () => window.clearInterval(timer)
  }, [start])
  if (!start) return null
  return <span className="mono">{formatDuration(now - start)}</span>
}

/**
 * What the agent is doing right now, derived from the tail of the thread.
 *
 * No new event is needed: the tool lifecycle already says "running" while a call
 * is streaming its arguments and "waiting" while it executes, and an assistant
 * item says "streaming" while text arrives. Everything else is the model
 * thinking, which is the longest and least visible stretch -- naming it is the
 * whole point of this component.
 */
type Phase = { label: string; detail?: string }

function phaseOf(thread: Thread, t: ReturnType<typeof useT>): Phase {
  const last = thread.items[thread.items.length - 1]
  if (last?.kind === 'tool' && (last.status === 'running' || last.status === 'waiting')) {
    return { label: t('phase.running'), detail: last.name }
  }
  if (last?.kind === 'assistant' && last.streaming) return { label: t('phase.writing') }
  if (last?.kind === 'reasoning' && last.streaming) return { label: t('reasoning.live') }
  return { label: t('phase.thinking') }
}

function RunningStatus({ thread }: { thread: Thread }) {
  const t = useT()
  const phase = phaseOf(thread, t)
  const rounds = thread.rounds

  return (
    <div className="run-status" role="status" aria-live="polite">
      <Spinner size="sm" className="run-status-mark" aria-label={t('phase.agentWorking')} />
      <span className="run-status-label">{phase.label}</span>
      {phase.detail ? <span className="run-status-detail mono">{phase.detail}</span> : null}
      {rounds > 0 ? (
        <span className="run-status-round mono">{t('phase.round', { n: rounds + 1 })}</span>
      ) : null}
      <Elapsed start={thread.startedAt} />
    </div>
  )
}

function UserTurn({ item }: { item: Extract<ThreadItem, { kind: 'user' }> }) {
  const t = useT()
  return (
    <article className="turn turn-user">
      <header className="turn-head">
        <span className="turn-avatar turn-avatar-user"><Icon name="spark" size={13} /></span>
        <span className="turn-author">{t('turn.you')}</span>
        {item.at ? <span className="turn-time mono">{clockTime(new Date(item.at).toISOString())}</span> : null}
      </header>
      {item.images && item.images.length > 0 ? (
        <div className="user-images">
          {item.images.map((src, index) => (
            <a
              key={index}
              className="user-image"
              href={src}
              target="_blank"
              rel="noreferrer"
              title={t('turn.openImage')}
            >
              <img src={src} alt={t('turn.attachment', { n: index + 1 })} />
            </a>
          ))}
        </div>
      ) : null}
      {item.text ? <div className="user-note" lang={cjkLang(item.text)}>{item.text}</div> : null}
    </article>
  )
}

function AssistantTurn({
  item,
  model,
  streaming
}: {
  item: Extract<ThreadItem, { kind: 'assistant' }>
  model?: string
  streaming: boolean
}) {
  const t = useT()
  return (
    <article className="turn turn-assistant">
      <header className="turn-head">
        <span className="turn-avatar turn-avatar-eva"><Icon name="spark" size={13} /></span>
        <span className="turn-author turn-author-eva">{t('turn.eva')}</span>
        {model ? <span className="turn-model mono">{basename(model)}</span> : null}
        {item.at ? <span className="turn-time mono">{clockTime(new Date(item.at).toISOString())}</span> : null}
      </header>
      {item.text ? (
        <Markdown>{item.text}</Markdown>
      ) : streaming ? (
        <div className="writing-line" aria-label={t('turn.writing')}>
          <span />
        </div>
      ) : null}
      {item.streaming && item.text ? <span className="stream-caret" aria-hidden="true" /> : null}
    </article>
  )
}

/**
 * The model's reasoning, folded into one line.
 *
 * Folded by default -- the answer is what a reader came for. While it streams it
 * opens so the pause before the first token has something to show, then closes
 * itself once the turn moves on, unless the reader opened it on purpose.
 */
function ReasoningTurn({ item }: { item: Extract<ThreadItem, { kind: 'reasoning' }> }) {
  const t = useT()
  const [open, setOpen] = useState(Boolean(item.streaming))
  const [touched, setTouched] = useState(false)
  const body = useRef<HTMLDivElement>(null)
  const count = item.text.replace(/\s+/g, ' ').trim().length

  useEffect(() => {
    if (!touched) setOpen(Boolean(item.streaming))
  }, [item.streaming, touched])

  // While it streams, the newest thought is the interesting one.
  useEffect(() => {
    if (!open || !item.streaming) return
    const element = body.current
    if (element) element.scrollTop = element.scrollHeight
  }, [item.text, item.streaming, open])

  return (
    <div className={clsx('reasoning', open && 'is-open', item.streaming && 'is-live')}>
      <button
        type="button"
        className="reasoning-head"
        onClick={() => {
          setTouched(true)
          setOpen((value) => !value)
        }}
        aria-expanded={open}
        aria-label={t('reasoning.aria')}
      >
        <span className="reasoning-glyph"><Icon name="spark" size={12} /></span>
        <span className="reasoning-title">{t('reasoning.title')}</span>
        <span className="reasoning-meta mono">
          {item.streaming ? t('reasoning.live') : t('reasoning.chars', { n: count })}
        </span>
        <span className="reasoning-chevron">
          <Icon name={open ? 'chevron-down' : 'chevron-right'} size={11} />
        </span>
      </button>
      {open ? (
        <div className="reasoning-body" ref={body} lang={cjkLang(item.text)}>
          {item.text || t('reasoning.empty')}
        </div>
      ) : null}
    </div>
  )
}

function Notice({ text }: { text: string }) {
  return (
    <div className="notice-row">
      <span className="notice-text">{text}</span>
    </div>
  )
}

function ErrorTurn({ message, code }: { message: string; code?: string }) {
  const t = useT()
  return (
    <div className="error-row" role="alert">
      <Icon name="alert" size={15} />
      <div>
        <div className="error-title">{code ?? t('error.run')}</div>
        <div className="error-message">{message}</div>
      </div>
    </div>
  )
}

const STARTERS = [
  {
    text: 'starter.review',
    hint: 'starter.reviewHint',
    icon: 'diff' as const
  },
  {
    text: 'starter.bug',
    hint: 'starter.bugHint',
    icon: 'search' as const
  },
  {
    text: 'starter.test',
    hint: 'starter.testHint',
    icon: 'terminal' as const
  }
] as const

function EmptyState({ thread }: { thread: Thread | null }) {
  const t = useT()
  const config = useApp((state) => state.config)
  const seedComposer = useApp((state) => state.seedComposer)
  const branch = config?.workspace.branch
  const preset = config?.tools.preset
  const sandbox = config?.sandbox.mode

  return (
    <div className="empty-state">
      <div className="empty-content">
        <div className="empty-orb" aria-hidden="true">
          <span className="empty-orb-ring" />
          <Icon name="spark" size={25} strokeWidth={1.25} />
        </div>
        <h1 className="empty-title">{t('empty.title')}</h1>
        <p className="empty-copy">{t('empty.copy')}</p>

        <div className="starter-list" aria-label={t('empty.starters')}>
          {STARTERS.map((starter) => (
            <button
              key={starter.text}
              type="button"
              className="starter"
              onClick={() => seedComposer(t(starter.text))}
            >
              <span className="starter-icon"><Icon name={starter.icon} size={16} /></span>
              <span className="starter-copy">
                <span className="starter-text" lang={cjkLang(t(starter.text))}>{t(starter.text)}</span>
                <span className="starter-hint" lang={cjkLang(t(starter.hint))}>{t(starter.hint)}</span>
              </span>
              <span className="starter-go">
                <Icon name="arrow-up-right" size={14} />
              </span>
            </button>
          ))}
        </div>

        <div className="empty-facts mono">
          {branch ? <span><Icon name="branch" size={11} />{branch}</span> : null}
          {preset ? <span>{t('empty.tools', { preset })}</span> : null}
          {sandbox ? <span><Icon name="lock" size={10} />{sandbox}</span> : null}
        </div>
      </div>
    </div>
  )
}

export function Conversation() {
  const thread = useActiveThread()
  const model = useApp((state) => state.config?.provider.model)
  const scrollRef = useRef<HTMLDivElement>(null)
  const [stick, setStick] = useState(true)

  const last = thread?.items[thread.items.length - 1]
  const tail =
    last?.kind === 'assistant'
      ? last.text.length
      : last?.kind === 'tool'
        ? (last.result?.length ?? 0)
        : 0
  const signature = thread ? `${thread.items.length}:${tail}:${thread.status}` : 'empty'

  useEffect(() => {
    if (!stick) return
    const element = scrollRef.current
    if (!element) return
    element.scrollTop = element.scrollHeight
  }, [signature, stick])

  useEffect(() => {
    setStick(true)
  }, [thread?.id, thread?.status])

  function onScroll() {
    const element = scrollRef.current
    if (!element) return
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight
    setStick(distance < 96)
  }

  if (!thread || thread.items.length === 0) {
    return (
      <div className="conversation-scroll" ref={scrollRef} onScroll={onScroll}>
        <EmptyState thread={thread} />
      </div>
    )
  }

  return (
    <div className="conversation-scroll" ref={scrollRef} onScroll={onScroll}>
      <div className={clsx('thread-list', thread.status === 'running' && 'is-running')}>
        {thread.items.map((item) => (
          <div key={item.id} className={clsx('thread-row', `row-${item.kind}`)}>
            <div className="thread-body">
              {item.kind === 'user' ? <UserTurn item={item} /> : null}
              {item.kind === 'assistant' ? (
                <AssistantTurn
                  item={item}
                  model={model}
                  streaming={Boolean(item.streaming)}
                />
              ) : null}
              {item.kind === 'reasoning' ? <ReasoningTurn item={item} /> : null}
              {item.kind === 'tool' ? <ToolSlip item={item} /> : null}
              {item.kind === 'notice' ? <Notice text={item.text} /> : null}
              {item.kind === 'error' ? <ErrorTurn message={item.message} code={item.code} /> : null}
            </div>
          </div>
        ))}
        {thread.status === 'running' ? (
          <div className="thread-row row-runstatus">
            <div className="thread-body">
              <RunningStatus thread={thread} />
            </div>
          </div>
        ) : null}
        <div className="thread-tail" aria-hidden="true" />
      </div>
    </div>
  )
}
