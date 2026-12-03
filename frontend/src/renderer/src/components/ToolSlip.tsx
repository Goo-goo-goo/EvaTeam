import { useMemo, useState } from 'react'
import clsx from 'clsx'
import { diffLines } from 'diff'
import type { ToolItem } from '../types'
import { useT } from '../store'
import { formatDuration } from '../lib/format'
import { Icon, toolIcon } from './Icons'
import { CopyButton } from './Primitives'

function arg(item: ToolItem, key: string): string {
  const value = item.args?.[key]
  return typeof value === 'string' ? value : ''
}

function targetOf(item: ToolItem, t: ReturnType<typeof useT>): string {
  switch (item.name) {
    case 'bash':
      return arg(item, 'command') || t('tool.shell')
    case 'read':
    case 'write':
    case 'edit':
      return arg(item, 'path') || t('tool.file')
    case 'grep':
      return arg(item, 'pattern') ? `/${arg(item, 'pattern')}/ ${arg(item, 'path') || ''}`.trim() : t('tool.search')
    case 'find':
      return arg(item, 'pattern') || t('tool.glob')
    case 'ls':
      return arg(item, 'path') || '.'
    case 'todo':
      return Array.isArray(item.args?.todos) ? t('tool.steps', { count: item.args.todos.length }) : t('tool.plan')
    default:
      return item.argsText ? item.argsText.slice(0, 72) : item.name
  }
}

function stripAnsi(text: string): string {
  // eslint-disable-next-line no-control-regex
  return text.replace(/\u001b\[[0-9;]*m/g, '')
}

function OutputBlock({ text, initialLines = 16 }: { text: string; initialLines?: number }) {
  const t = useT()
  const [showAll, setShowAll] = useState(false)
  const clean = stripAnsi(text).replace(/\s+$/, '')
  const lines = clean.split('\n')
  const clipped = !showAll && lines.length > initialLines
  const shown = clipped ? lines.slice(0, initialLines) : lines
  return (
    <div className="tool-output-wrap">
      <pre className="tool-output">{shown.join('\n') || t('tool.noOutput')}</pre>
      {clipped ? (
        <button type="button" className="show-more" onClick={() => setShowAll(true)}>
          {t('tool.showAll', { count: lines.length })}
        </button>
      ) : null}
    </div>
  )
}

function CodePreview({ text, max = 22 }: { text: string; max?: number }) {
  const t = useT()
  const [showAll, setShowAll] = useState(false)
  const lines = text.replace(/\s+$/, '').split('\n')
  const clipped = !showAll && lines.length > max
  return (
    <div className="tool-output-wrap">
      <pre className="tool-output added-lines">
        {(clipped ? lines.slice(0, max) : lines)
          .map((line, index) => `+ ${String(index + 1).padStart(3, ' ')}  ${line}`)
          .join('\n')}
      </pre>
      {clipped ? (
        <button type="button" className="show-more" onClick={() => setShowAll(true)}>
          {t('tool.showAll', { count: lines.length })}
        </button>
      ) : null}
    </div>
  )
}

interface DiffRow {
  kind: 'add' | 'del' | 'same'
  text: string
}

function diffRows(oldText: string, newText: string, limit = 36): { rows: DiffRow[]; added: number; removed: number; hidden: number } {
  const parts = diffLines(oldText, newText)
  const rows: DiffRow[] = []
  let added = 0
  let removed = 0
  for (const part of parts) {
    const lines = part.value.replace(/\n$/, '').split('\n')
    for (const line of lines) {
      if (part.added) {
        added += 1
        rows.push({ kind: 'add', text: line })
      } else if (part.removed) {
        removed += 1
        rows.push({ kind: 'del', text: line })
      } else {
        rows.push({ kind: 'same', text: line })
      }
    }
  }
  return {
    rows: rows.slice(0, limit),
    added,
    removed,
    hidden: Math.max(0, rows.length - limit)
  }
}

function EditDiff({ item }: { item: ToolItem }) {
  const t = useT()
  const oldText = arg(item, 'old')
  const newText = arg(item, 'new')
  const { rows, added, removed, hidden } = useMemo(
    () => diffRows(oldText, newText),
    [oldText, newText]
  )
  return (
    <div className="edit-diff">
      <div className="diff-head">
        <span className="mono">{added + removed === 0 ? t('tool.unchanged') : t('tool.replacement')}</span>
        <span className="diff-stats">
          <span className="add">+{added}</span>
          <span className="del">−{removed}</span>
        </span>
      </div>
      <pre className="diff-body">
        {rows.map((row, index) => (
          <span key={index} className={clsx('diff-row', `diff-${row.kind}`)}>
            <span className="diff-sign">{row.kind === 'add' ? '+' : row.kind === 'del' ? '−' : ' '}</span>
            <span>{row.text || ' '}</span>
            {'\n'}
          </span>
        ))}
        {hidden > 0 ? <span className="diff-more">{t('tool.more', { count: hidden })}</span> : null}
      </pre>
    </div>
  )
}

function WritePreview({ item }: { item: ToolItem }) {
  const t = useT()
  const content = arg(item, 'content')
  return (
    <div className="edit-diff">
      <div className="diff-head">
        <span className="mono">{t('tool.newFile')}</span>
        <span className="diff-stats">
          <span className="add">+{content ? content.split('\n').length : 0}</span>
        </span>
      </div>
      <CodePreview text={content || t('tool.emptyFile')} />
    </div>
  )
}

function Body({ item }: { item: ToolItem }) {
  const t = useT()
  if (item.status === 'running' || item.status === 'waiting') {
    return (
      <div className="tool-running">
        <span className="running-line" />
        <span>{item.status === 'waiting' ? t('tool.executing') : t('tool.reading')}</span>
      </div>
    )
  }

  if (item.isError) {
    return (
      <div className="tool-error">
        <div className="tool-error-head">
          <Icon name="alert" size={13} />
          <span>{t('tool.error')}</span>
        </div>
        <OutputBlock text={item.result ?? t('tool.errorNoMessage')} initialLines={24} />
      </div>
    )
  }

  if (item.name === 'edit') return <EditDiff item={item} />
  if (item.name === 'write') return <WritePreview item={item} />

  if (item.name === 'bash') {
    return (
      <>
        <div className="bash-command">
          <span className="bash-prompt">$</span>
          <code>{arg(item, 'command')}</code>
        </div>
        <OutputBlock text={item.result ?? ''} initialLines={20} />
      </>
    )
  }

  if (item.name === 'todo') return <OutputBlock text={item.result ?? ''} initialLines={20} />

  if (item.result) return <OutputBlock text={item.result} initialLines={18} />

  return (
    <div className="tool-empty">
      <span className="mono">{item.argsText || t('tool.noArgs')}</span>
    </div>
  )
}

export function ToolSlip({ item }: { item: ToolItem }) {
  const t = useT()
  // Folded by default, always: a run is read as answer first, evidence on
  // request. An error keeps its red edge, but it no longer takes over the
  // transcript.
  const [open, setOpen] = useState(false)
  const expanded = open
  const duration = item.endedAt ? formatDuration(item.endedAt - item.startedAt) : ''
  const status =
    item.status === 'running'
      ? t('tool.working')
      : item.status === 'waiting'
        ? t('tool.running')
        : item.isError
          ? t('tool.error')
          : duration

  return (
    <div
      className={clsx(
        'tool-slip',
        expanded && 'is-open',
        item.isError && 'is-error',
        item.status === 'running' && 'is-running'
      )}
    >
      <button
        type="button"
        className="tool-head"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={expanded}
        title={targetOf(item, t)}
      >
        <span className="tool-glyph">
          <Icon name={toolIcon(item.name)} size={13} />
        </span>
        <span className="tool-name">{item.name}</span>
        <span className="tool-target">{targetOf(item, t)}</span>
        <span className={clsx('tool-meta', item.isError && 'is-error')}>
          {item.isError ? <Icon name="alert" size={11} /> : null}
          {status}
        </span>
        <span className="tool-chevron">
          <Icon name={expanded ? 'chevron-down' : 'chevron-right'} size={11} />
        </span>
      </button>
      {expanded ? (
        <div className="tool-body">
          <Body item={item} />
          {item.result && item.name !== 'bash' && item.name !== 'read' && item.name !== 'grep' && item.name !== 'find' && item.name !== 'ls' && item.name !== 'todo' ? (
            <div className="tool-footer">
              <span className="mono">{item.result}</span>
              <CopyButton text={item.result} label={t('tool.copyResult')} />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
