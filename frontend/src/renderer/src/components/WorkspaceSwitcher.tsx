import { useEffect, useRef } from 'react'
import clsx from 'clsx'
import { Button, Glass } from 'glisse'
import { useApp, useT } from '../store'
import { Icon } from './Icons'

/**
 * Which folder the agent is working in.
 *
 * Switching restarts the bridge on the new folder, so the main process reloads
 * the renderer once it is ready; this menu only starts that.
 */
export function WorkspaceSwitcher() {
  const t = useT()
  const workspaces = useApp((state) => state.workspaces)
  const open = useApp((state) => state.workspaceMenuOpen)
  const current = workspaces?.current ?? null
  const error = useApp((state) => state.workspaceError)
  const config = useApp((state) => state.config)
  const setOpen = useApp((state) => state.setWorkspaceMenu)
  const addWorkspace = useApp((state) => state.addWorkspace)
  const selectWorkspace = useApp((state) => state.selectWorkspace)
  const forgetWorkspace = useApp((state) => state.forgetWorkspace)
  const ref = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!open) return
    function onDown(event: MouseEvent): void {
      if (!ref.current?.contains(event.target as Node)) setOpen(false)
    }
    function onKey(event: KeyboardEvent): void {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open, setOpen])

  // Browser preview has no bridge to switch; the name is still worth showing.
  if (!window.eva) {
    const name = config?.workspace.name
    return name ? (
      <span className="workspace-static" title={config?.workspace.path}>
        <Icon name="folder" size={13} />
        {name}
      </span>
    ) : null
  }

  const entries = workspaces?.recent ?? []
  const label = current ? (entries.find((entry) => entry.path === current)?.name ?? current) : t('ws.noWorkspace')

  return (
    <div className="workspace" ref={ref}>
      <Button
        variant="glass"
        size="sm"
        className={clsx('workspace-button', open && 'is-open')}
        onClick={() => setOpen(!open)}
        icon={<Icon name={open ? 'folder-open' : 'folder'} />}
        aria-haspopup="menu"
        aria-expanded={open}
        title={current ?? t('ws.choose')}
      >
        <span className="workspace-name">{label}</span>
        <Icon name="chevron-down" size={10} />
      </Button>

      {open ? (
        <Glass variant="regular" className="workspace-menu" role="menu">
          <div className="workspace-menu-head">{t('ws.label')}</div>
          <div className="workspace-list">
            {entries.length === 0 ? (
              <div className="workspace-empty">{t('ws.none')}</div>
            ) : (
              entries.map((entry) => {
                const active = entry.path === current
                return (
                  <div
                    key={entry.path}
                    className={clsx(
                      'workspace-row',
                      active && 'is-active',
                      !entry.available && 'is-missing'
                    )}
                  >
                    <button
                      type="button"
                      className="workspace-row-main"
                      onClick={() => void selectWorkspace(entry.path)}
                      disabled={!entry.available}
                      title={entry.path}
                    >
                      <span className="workspace-dot" aria-hidden="true" />
                      <span className="workspace-row-text">
                        <span className="workspace-row-name">{entry.name}</span>
                        <span className="workspace-row-path mono">{entry.path}</span>
                      </span>
                      {active ? <Icon name="check" size={12} /> : null}
                    </button>
                    {active ? null : (
                      <button
                        type="button"
                        className="workspace-row-forget"
                        onClick={() => void forgetWorkspace(entry.path)}
                        title={t('ws.forget')}
                        aria-label={t('ws.removeLabel', { name: entry.name })}
                      >
                        <Icon name="close" size={11} />
                      </button>
                    )}
                  </div>
                )
              })
            )}
          </div>

          {error ? <div className="workspace-error">{error}</div> : null}

          <button type="button" className="workspace-add" onClick={() => void addWorkspace()}>
            <Icon name="plus" size={12} /> {t('ws.add')}
          </button>
        </Glass>
      ) : null}
    </div>
  )
}
