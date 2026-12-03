import { useApp, useT } from '../store'
import { compactNumber, formatNumber, homeShort, percent } from '../lib/format'
import { StatusDot } from './Primitives'

export function StatusBar() {
  const t = useT()
  const config = useApp((state) => state.config)
  const runtime = useApp((state) => state.runtime)
  const demo = useApp((state) => state.demo)
  const changes = useApp((state) => state.changes)
  const thread = useApp((state) =>
    state.activeId ? state.threads[state.activeId] ?? null : null
  )

  const budget = thread?.contextBudget ?? config?.provider.max_input_tokens ?? null
  const used = thread?.contextTokens ?? 0
  const ratio = percent(used, budget)
  const path = config?.workspace.path ?? ''
  const branch = changes?.branch ?? config?.workspace.branch

  return (
    <footer className="statusbar">
      <div className="status-left">
        <span className="status-connection">
          <StatusDot tone={demo ? 'muted' : 'live'} pulse={!demo} />
          <span>{demo ? t('status.preview') : t('status.live')}</span>
        </span>
        <span className="status-divider" aria-hidden="true" />
        <span className="status-path mono" title={path}>
          {path ? homeShort(path) : runtime?.serverUrl ?? t('rail.notConnected')}
        </span>
        {branch ? (
          <>
            <span className="status-divider" aria-hidden="true" />
            <span className="mono">{branch}</span>
          </>
        ) : null}
        {changes && changes.files.length > 0 ? (
          <span className="mono status-changes">
            {t('status.changed', { count: changes.files.length })}
          </span>
        ) : null}
      </div>
      <div className="status-right">
        <span className="mono">{config?.provider.model ?? t('status.noModel')}</span>
        <span className="status-divider" aria-hidden="true" />
        <span className="mono" title={budget ? t('status.tokens', { used: formatNumber(used), limit: formatNumber(budget) }) : undefined}>
          {budget ? `${compactNumber(used)} / ${compactNumber(budget)}` : t('status.ctxOff')}
          {budget ? <span className="status-ratio"> ({Math.round(ratio)}%)</span> : null}
        </span>
        <span className="status-divider" aria-hidden="true" />
        <span className="mono">{config?.tools.preset ?? '—'}</span>
        <span className="status-divider" aria-hidden="true" />
        <span className="mono">{config?.sandbox.mode ?? '—'}</span>
        <span className="status-divider" aria-hidden="true" />
        <span className="mono status-version">v{runtime?.version ?? '0.2.0'}</span>
      </div>
    </footer>
  )
}
