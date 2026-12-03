import clsx from 'clsx'
import { Button, Glass, Progress, SegmentedControl } from 'glisse'
import { useActiveThread, useApp, useT } from '../store'
import type { RightTab, TreeNode } from '../types'
import {
  basename,
  compactNumber,
  formatNumber,
  percent,
  signed
} from '../lib/format'
import { Icon } from './Icons'

function fileTone(name: string): string {
  const extension = name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : ''
  if (extension === 'py') return 'tone-py'
  if (['ts', 'tsx', 'js', 'jsx'].includes(extension)) return 'tone-ts'
  if (['json', 'toml', 'yaml', 'yml'].includes(extension)) return 'tone-config'
  if (['md', 'txt'].includes(extension)) return 'tone-doc'
  return ''
}

function TreeRow({ node, depth }: { node: TreeNode; depth: number }) {
  const collapsedDirs = useApp((state) => state.collapsedDirs)
  const toggleDir = useApp((state) => state.toggleDir)
  const openFile = useApp((state) => state.openFile)
  const isDir = node.type === 'dir'
  const collapsed = Boolean(collapsedDirs[node.path])

  return (
    <div className="tree-branch">
      <button
        type="button"
        className={clsx('tree-row', isDir && 'is-dir')}
        style={{ paddingLeft: 6 + depth * 13 }}
        onClick={() => (isDir ? toggleDir(node.path) : void openFile(node.path))}
        aria-expanded={isDir ? !collapsed : undefined}
        title={node.path}
      >
        <span className={clsx('tree-chevron', !isDir && 'is-hidden')}>
          {isDir ? <Icon name={collapsed ? 'chevron-right' : 'chevron-down'} size={10} /> : null}
        </span>
        <span className={clsx('tree-icon', !isDir && fileTone(node.name))}>
          <Icon name={isDir ? (collapsed ? 'folder' : 'folder-open') : 'file'} size={13} />
        </span>
        <span className="tree-name">{node.name}</span>
      </button>
      {isDir && !collapsed && node.children?.length ? (
        <div className="tree-children">
          {node.children.map((child) => (
            <TreeRow key={child.path} node={child} depth={depth + 1} />
          ))}
        </div>
      ) : null}
    </div>
  )
}

function FilesTab() {
  const t = useT()
  const tree = useApp((state) => state.tree)
  const config = useApp((state) => state.config)
  const branch = config?.workspace.branch
  const count = tree?.children?.length ?? 0

  return (
    <div className="workshop-panel">
      <div className="workshop-section-head">
        <div>
          <div className="workshop-title">{config?.workspace.name ?? t('rail.workspace')}</div>
          <div className="workshop-sub mono">
            {branch ? t('files.branch', { branch }) : t('files.noBranch')}
            <span className="sep" />
            {t('files.entries', { count })}
          </div>
        </div>
      </div>
      <div className="tree">
        {tree?.children?.length ? (
          tree.children.map((node) => <TreeRow key={node.path} node={node} depth={0} />)
        ) : (
          <p className="panel-empty">{t('files.empty')}</p>
        )}
      </div>
      <p className="panel-footnote">{t('files.note')}</p>
    </div>
  )
}

function ChangesTab() {
  const t = useT()
  const changes = useApp((state) => state.changes)
  const openDiff = useApp((state) => state.openDiff)
  const demo = useApp((state) => state.demo)

  if (!changes) {
    return <div className="workshop-panel panel-empty">{t('changes.reading')}</div>
  }

  if (!changes.is_git) {
    return (
      <div className="workshop-panel">
        <div className="panel-empty">
          <Icon name="branch" size={16} />
          <p>{t('changes.notGit')}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="workshop-panel">
      <div className="change-summary">
        <div>
          <div className="workshop-title">
            {changes.files.length === 0 ? t('changes.clean') : t('changes.count', { count: changes.files.length })}
          </div>
          <div className="workshop-sub mono">
            {changes.branch ?? t('changes.detached')}
            {changes.files.length > 0 ? (
              <>
                <span className="sep" />
                <span className="add">{signed(changes.additions)}</span>
                <span className="del">−{changes.deletions}</span>
              </>
            ) : null}
          </div>
        </div>
        {changes.files.length === 0 ? (
          <span className="clean-mark">
            <Icon name="check" size={14} />
          </span>
        ) : null}
      </div>

      {changes.files.length > 0 ? (
        <div className="change-list">
          {changes.files.map((file) => (
            <button
              key={file.path}
              type="button"
              className="change-row"
              onClick={() => void openDiff(file.path)}
              title={file.path}
            >
              <span
                className={clsx(
                  'change-code mono',
                  file.code === 'A' || file.code === '??'
                    ? 'code-add'
                    : file.code === 'D'
                      ? 'code-del'
                      : 'code-mod'
                )}
              >
                {file.code === '??' ? 'A' : file.code}
              </span>
              <span className="change-path">
                <span className="change-dir">{file.path.includes('/') ? file.path.slice(0, file.path.lastIndexOf('/') + 1) : ''}</span>
                <span className="change-name">{basename(file.path)}</span>
              </span>
              <span className="change-stats mono">
                {file.additions > 0 ? <span className="add">+{file.additions}</span> : null}
                {file.deletions > 0 ? <span className="del">−{file.deletions}</span> : null}
              </span>
            </button>
          ))}
        </div>
      ) : (
        <p className="panel-footnote">{t('changes.untouched')}</p>
      )}

      <p className="panel-footnote">
        {demo ? t('changes.demo') : t('changes.note')}
      </p>
    </div>
  )
}

function ContextTab() {
  const t = useT()
  const thread = useActiveThread()
  const config = useApp((state) => state.config)
  const sandbox = config?.sandbox
  const provider = config?.provider

  const budget = thread?.contextBudget ?? provider?.max_input_tokens ?? null
  const used = thread?.contextTokens ?? 0
  const ratio = percent(used, budget)
  const input = thread?.usage.input_tokens ?? 0
  const output = thread?.usage.output_tokens ?? 0
  const rounds = thread?.rounds ?? 0

  return (
    <div className="workshop-panel context-panel">
      <div className="context-head">
        <div>
          <div className="workshop-title">{t('context.budget')}</div>
          <div className="workshop-sub mono">{t('context.sub')}</div>
        </div>
        <span className="context-pct mono">{budget ? `${Math.round(ratio)}%` : '—'}</span>
      </div>

      <div className="budget">
        <Progress
          className="budget-bar"
          value={budget ? used : 0}
          max={budget ?? 100}
          aria-label={t('context.used')}
        />
        <div className="budget-labels mono">
          <span>
            {formatNumber(used)} <span className="muted">{t('context.held')}</span>
          </span>
          <span className="muted">{budget ? formatNumber(budget) : t('common.notConfigured')}</span>
        </div>
      </div>

      <div className="context-rows">
        <div className="context-row">
          <span>{t('context.compaction')}</span>
          <span className="mono">80%</span>
        </div>
        <div className="context-row">
          <span>{t('context.emergency')}</span>
          <span className="mono">95%</span>
        </div>
        <div className="context-row">
          <span>{t('context.rounds')}</span>
          <span className="mono">{rounds}</span>
        </div>
        <div className="context-row">
          <span>{t('context.prompt')}</span>
          <span className="mono">{compactNumber(input)}</span>
        </div>
        <div className="context-row">
          <span>{t('context.completion')}</span>
          <span className="mono">{compactNumber(output)}</span>
        </div>
        <div className="context-row">
          <span>{t('context.preset')}</span>
          <span className="mono">{config?.tools.preset ?? '—'}</span>
        </div>
      </div>

      <div className="context-tools">
        <div className="context-tools-label">{t('context.tools')}</div>
        <div className="tool-names">
          {config?.tools.names.map((name) => (
            <span key={name} className="tool-name-chip mono">
              {name}
            </span>
          ))}
        </div>
      </div>

      <div className="sandbox-block">
        <div className="sandbox-head">
          <Icon name="lock" size={13} />
          <span>{t('context.sandbox')}</span>
          <span className="sandbox-mode mono">{sandbox?.mode ?? t('common.unknown')}</span>
        </div>
        <div className="sandbox-row">
          <span>bash</span>
          <span className="mono">{sandbox?.bash === 'kernel' ? t('context.kernel') : t('context.process')}</span>
        </div>
        <div className="sandbox-row">
          <span>{t('context.fileTools')}</span>
          <span className="mono">{sandbox?.files === 'guarded' ? t('context.inProcess') : t('context.open')}</span>
        </div>
        <p className="sandbox-note">{t('context.sandboxNote')}</p>
      </div>
    </div>
  )
}

export function EvidenceRail() {
  const t = useT()
  const rightTab = useApp((state) => state.rightTab)
  const setRightTab = useApp((state) => state.setRightTab)
  const workshopOpen = useApp((state) => state.workshopOpen)
  const changes = useApp((state) => state.changes)
  const refreshWorkspace = useApp((state) => state.refreshWorkspace)
  const toggleWorkshop = useApp((state) => state.toggleWorkshop)
  const changed = changes?.files.length ?? 0

  return (
    <>
      <aside className={clsx('workshop', workshopOpen && 'is-open')} aria-label={t('evidence.workshop')}>
        <Glass variant="regular" className="workshop-card">
          <div className="workshop-tabs">
            <SegmentedControl
              aria-label={t('evidence.views')}
              size="sm"
              value={rightTab}
              onValueChange={(value) => setRightTab(value as RightTab)}
              items={[
                { value: 'files', label: t('evidence.files') },
                {
                  value: 'changes',
                  label: (
                    <span className="seg-label">
                      {t('evidence.changes')}
                      {changed > 0 ? <span className="seg-count">{changed}</span> : null}
                    </span>
                  )
                },
                { value: 'context', label: t('evidence.context') }
              ]}
            />
            <Button
              variant="glass"
              size="sm"
              onClick={() => void refreshWorkspace()}
              icon={<Icon name="refresh" />}
              aria-label={t('evidence.refresh')}
              title={t('evidence.refresh')}
            />
            <Button
              variant="glass"
              size="sm"
              className="workshop-close"
              onClick={toggleWorkshop}
              icon={<Icon name="close" />}
              aria-label={t('evidence.close')}
              title={t('evidence.close')}
            />
          </div>

          <div className="workshop-scroll">
            {rightTab === 'files' ? <FilesTab /> : null}
            {rightTab === 'changes' ? <ChangesTab /> : null}
            {rightTab === 'context' ? <ContextTab /> : null}
          </div>
        </Glass>
      </aside>
      {workshopOpen ? (
        <div className="workshop-scrim" onClick={toggleWorkshop} aria-hidden="true" />
      ) : null}
    </>
  )
}
