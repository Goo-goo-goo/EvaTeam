import { useEffect, useMemo, useRef } from 'react'
import clsx from 'clsx'
import { Button, Glass } from 'glisse'
import { useApp, useT } from '../store'
import { Icon } from './Icons'
import { CopyButton } from './Primitives'
import { languageFor } from '../lib/format'

interface DiffLine {
  kind: 'add' | 'del' | 'same' | 'meta'
  text: string
  oldNo?: number
  newNo?: number
}

function parsePatch(patch: string): DiffLine[] {
  const lines = patch.split('\n')
  const rows: DiffLine[] = []
  let oldNo = 0
  let newNo = 0

  for (const raw of lines) {
    if (raw.startsWith('@@')) {
      const match = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(raw)
      if (match) {
        oldNo = Number(match[1])
        newNo = Number(match[2])
      }
      rows.push({ kind: 'meta', text: raw })
      continue
    }
    if (
      raw.startsWith('diff --git') ||
      raw.startsWith('index ') ||
      raw.startsWith('new file') ||
      raw.startsWith('deleted file') ||
      raw.startsWith('similarity') ||
      raw.startsWith('rename ') ||
      raw.startsWith('--- ') ||
      raw.startsWith('+++ ') ||
      raw.startsWith('\\ No newline')
    ) {
      rows.push({ kind: 'meta', text: raw })
      continue
    }
    if (raw.startsWith('+')) {
      rows.push({ kind: 'add', text: raw.slice(1), newNo })
      newNo += 1
    } else if (raw.startsWith('-')) {
      rows.push({ kind: 'del', text: raw.slice(1), oldNo })
      oldNo += 1
    } else if (raw.startsWith(' ')) {
      rows.push({ kind: 'same', text: raw.slice(1), oldNo, newNo })
      oldNo += 1
      newNo += 1
    } else if (raw === '') {
      continue
    } else {
      rows.push({ kind: 'meta', text: raw })
    }
  }
  return rows.slice(0, 2_000)
}

function DiffView({ patch }: { patch: string }) {
  const t = useT()
  const rows = useMemo(() => parsePatch(patch), [patch])
  const additions = rows.filter((row) => row.kind === 'add').length
  const deletions = rows.filter((row) => row.kind === 'del').length

  return (
    <div className="diff-view">
      <div className="diff-summary mono">
        <span className="add">+{additions}</span>
        <span className="del">−{deletions}</span>
        <span className="muted">{t('viewer.lines', { count: rows.length })}</span>
      </div>
      <div className="diff-table">
        {rows.map((row, index) => (
          <div key={index} className={clsx('diff-line', `line-${row.kind}`)}>
            <span className="line-no">{row.oldNo ?? ''}</span>
            <span className="line-no">{row.newNo ?? ''}</span>
            <span className="line-sign">
              {row.kind === 'add' ? '+' : row.kind === 'del' ? '−' : ''}
            </span>
            <span className="line-text">{row.text || ' '}</span>
          </div>
        ))}
      </div>
      {rows.length >= 2_000 ? (
        <p className="viewer-note">{t('viewer.longPatch')}</p>
      ) : null}
    </div>
  )
}

function FileView({ content }: { content: string }) {
  const lines = content.split('\n')
  return (
    <div className="file-view">
      <div className="diff-table">
        {lines.map((line, index) => (
          <div className="diff-line line-same" key={index}>
            <span className="line-no">{index + 1}</span>
            <span className="line-sign" />
            <span className="line-text">{line || ' '}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export function Viewer() {
  const t = useT()
  const viewer = useApp((state) => state.viewer)
  const close = useApp((state) => state.closeViewer)
  const config = useApp((state) => state.config)
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!viewer) return
    closeRef.current?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') close()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [viewer, close])

  if (!viewer) return null

  const absolute = config?.workspace.path ? `${config.workspace.path}/${viewer.path}` : viewer.path

  return (
    <div
      className="overlay viewer-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) close()
      }}
    >
      <Glass
        variant="regular"
        className="viewer"
        role="dialog"
        aria-modal="true"
        aria-label={viewer.path}
      >
        <header className="viewer-head">
          <div className="viewer-title">
            <span className="viewer-icon">
              <Icon name={viewer.kind === 'diff' ? 'diff' : 'file'} size={14} />
            </span>
            <span className="viewer-path mono">{viewer.path}</span>
          </div>
          <div className="viewer-actions">
            <CopyButton text={absolute} label={t('viewer.copyPath')} />
            {window.eva ? (
              <Button
                variant="glass"
                size="sm"
                onClick={() => void window.eva?.reveal(absolute)}
                icon={<Icon name="external" />}
                aria-label={t('viewer.reveal')}
                title={t('viewer.reveal')}
              />
            ) : null}
            <Button
              ref={closeRef}
              variant="glass"
              size="sm"
              onClick={close}
              icon={<Icon name="close" />}
              aria-label={t('viewer.close')}
              title={t('viewer.close')}
            />
          </div>
        </header>

        <div className="viewer-body">
          {viewer.loading ? (
            <div className="viewer-loading mono">{t('viewer.reading', { path: viewer.path })}</div>
          ) : viewer.error ? (
            <div className="viewer-error">
              <Icon name="alert" size={16} />
              <p>{viewer.error}</p>
            </div>
          ) : viewer.kind === 'diff' ? (
            viewer.patch ? (
              <DiffView patch={viewer.patch} />
            ) : (
              <div className="viewer-empty">{t('viewer.noPatch')}</div>
            )
          ) : viewer.content ? (
            <>
              <div className="file-meta mono">
                <span>{languageFor(viewer.path)}</span>
                {viewer.truncated ? <span>{t('viewer.truncated')}</span> : null}
              </div>
              <FileView content={viewer.content} />
            </>
          ) : (
            <div className="viewer-empty">{t('viewer.empty')}</div>
          )}
        </div>
      </Glass>
    </div>
  )
}
