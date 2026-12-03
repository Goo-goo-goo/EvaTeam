import { useEffect } from 'react'
import clsx from 'clsx'
import { Button, SidebarTrigger, Toolbar, useSidebar } from 'glisse'
import { useActiveThread, useApp, useT } from '../store'
import { cjkLang } from '../lib/format'
import { Icon } from './Icons'
import { Kbd } from './Primitives'
import { WorkspaceSwitcher } from './WorkspaceSwitcher'

export function TopBar() {
  const t = useT()
  const thread = useActiveThread()
  const config = useApp((state) => state.config)
  const changes = useApp((state) => state.changes)
  const workshopOpen = useApp((state) => state.workshopOpen)
  const toggleWorkshop = useApp((state) => state.toggleWorkshop)
  const setPalette = useApp((state) => state.setPalette)
  const setRightTab = useApp((state) => state.setRightTab)
  const rightTab = useApp((state) => state.rightTab)
  const { isMobile, toggleSidebar } = useSidebar()

  // ⌘B is handled by the store on desktop; the mobile drawer lives in the
  // provider, so it needs its own binding there.
  useEffect(() => {
    if (!isMobile) return
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'b') {
        event.preventDefault()
        toggleSidebar()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isMobile, toggleSidebar])

  const branch = config?.workspace.branch
  const dirty = changes?.files.length ?? 0
  const status = thread?.status ?? 'idle'

  return (
    <header className="topbar" data-glisse-backdrop="">
      <Toolbar
        aria-label={t('top.toolbar')}
        className="topbar-toolbar"
        items={[
          <SidebarTrigger
            key="threads"
            size="sm"
            icon={<Icon name="sidebar" />}
            aria-label={t('top.toggleThreads')}
            title={`${t('top.toggleThreads')} (⌘B)`}
          />,
          <div className="thread-heading" key="title">
            <h2 className="thread-title" lang={cjkLang(thread?.title)}>{thread?.title || t('rail.newThread')}</h2>
            <span className={clsx('thread-state', `state-${status}`)}>
              {status === 'running' ? (
                <><span className="live-dot" /> {t('top.working')}</>
              ) : status === 'failed' ? (
                t('top.failed')
              ) : status === 'stopped' ? (
                t('top.stopped')
              ) : (
                t('top.idle')
              )}
            </span>
          </div>,
          'spacer',
          <WorkspaceSwitcher key="workspace" />,
          branch ? (
            <button
              type="button"
              key="branch"
              className={clsx('topbar-meta', rightTab === 'changes' && dirty > 0 && 'is-active')}
              onClick={() => setRightTab(dirty > 0 ? 'changes' : 'files')}
              title={t('top.branch')}
            >
              <Icon name="branch" size={13} />
              <span className="mono">{branch}</span>
              {dirty > 0 ? <span className="meta-count">{dirty}</span> : null}
            </button>
          ) : null,
          <Button
            key="commands"
            size="sm"
            className="palette-trigger"
            onClick={() => setPalette(true)}
            icon={<Icon name="search" />}
            aria-label={t('top.searchLabel')}
            title={t('top.searchTitle')}
          >
            <span>{t('top.search')}</span>
            <Kbd>⌘K</Kbd>
          </Button>,
          <Button
            key="workshop"
            variant="glass"
            size="sm"
            className={clsx('topbar-toggle', workshopOpen && 'is-on')}
            onClick={toggleWorkshop}
            icon={<Icon name="panel" />}
            aria-label={workshopOpen ? t('top.hideWorkshop') : t('top.showWorkshop')}
            title={`${workshopOpen ? t('top.hideWorkshop') : t('top.showWorkshop')} (⌘J)`}
          />
        ].filter(Boolean)}
      />
    </header>
  )
}
