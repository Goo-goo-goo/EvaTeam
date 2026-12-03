import {
  Button,
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuAction,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarSeparator,
  useSidebar
} from 'glisse'
import { useApp, useT } from '../store'
import { groupSessions, cjkLang, relativeTime } from '../lib/format'
import brandIcon from '../assets/icon.png'
import { Icon } from './Icons'
import { Kbd } from './Primitives'

export function ThreadRail() {
  const t = useT()
  const language = useApp((state) => state.language)
  const sessions = useApp((state) => state.sessions)
  const activeId = useApp((state) => state.activeId)
  const config = useApp((state) => state.config)
  const selectThread = useApp((state) => state.selectThread)
  const newThread = useApp((state) => state.newThread)
  const setSettings = useApp((state) => state.setSettings)
  const archived = useApp((state) => state.archived)
  const archivedOpen = useApp((state) => state.archivedOpen)
  const archiveThread = useApp((state) => state.archiveThread)
  const restoreThread = useApp((state) => state.restoreThread)
  const setArchivedOpen = useApp((state) => state.setArchivedOpen)
  const runtime = useApp((state) => state.runtime)
  const version = (runtime?.version ?? '0.2.0').split('.').slice(0, 2).join('.')
  const { toggleSidebar } = useSidebar()
  const groups = groupSessions(sessions, language)

  return (
    <Sidebar className="rail" side="start" collapsible="offcanvas" aria-label={t('rail.threads')}>
      <SidebarHeader className="rail-header">
        <div className="rail-brand">
          <span className="brand-glyph">
            <img className="brand-mark" src={brandIcon} alt="" />
          </span>
          <span className="brand-word">EvaTeam</span>
          <span className="brand-version mono">{version}</span>
          <Button
            variant="glass"
            size="sm"
            className="rail-close"
            onClick={toggleSidebar}
            icon={<Icon name="close" />}
            aria-label={t('rail.close')}
            title={t('rail.close')}
          />
        </div>
        <Button
          variant="filled"
          className="new-thread"
          icon={<Icon name="plus" />}
          onClick={() => void newThread()}
        >
          <span>{t('rail.newThread')}</span>
          <Kbd>⌘N</Kbd>
        </Button>
      </SidebarHeader>

      <SidebarContent className="rail-scroll">
        {groups.length === 0 ? (
          <p className="rail-empty">{t('rail.empty')}</p>
        ) : (
          groups.map((group) => (
            <SidebarGroup className="rail-group" key={group.label}>
              <SidebarGroupLabel className="rail-group-label">{group.label}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
                  {group.sessions.map((session) => (
                    <SidebarMenuItem key={session.id} className="rail-thread-wrap">
                      <SidebarMenuButton
                        className="rail-thread"
                        isActive={session.id === activeId}
                        onClick={() => void selectThread(session.id)}
                        tooltip={session.title}
                      >
                        <span className="rail-thread-body">
                          <span className="rail-thread-title" lang={cjkLang(session.title)}>{session.title}</span>
                          <span className="rail-thread-meta mono">
                            {session.status === 'running' ? (
                              <span className="live-dot" aria-label={t('rail.running')} />
                            ) : session.status === 'failed' ? (
                              <span className="failed-dot" aria-label={t('rail.failed')} />
                            ) : null}
                            <span>{relativeTime(session.updated_at, language)}</span>
                          </span>
                        </span>
                      </SidebarMenuButton>
                      <SidebarMenuAction
                        className="rail-thread-action"
                        showOnHover
                        onClick={() => void archiveThread(session.id)}
                        title={t('rail.archive')}
                        aria-label={t('rail.archiveLabel', { title: session.title })}
                      >
                        <Icon name="more" size={13} />
                      </SidebarMenuAction>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))
        )}

        <SidebarSeparator className="rail-separator" />
        <SidebarGroup className="rail-archived">
          <button
            type="button"
            className="rail-archived-toggle"
            onClick={() => setArchivedOpen(!archivedOpen)}
            aria-expanded={archivedOpen}
          >
            <Icon name={archivedOpen ? 'chevron-down' : 'chevron-right'} size={11} />
            <span>{t('rail.archived')}</span>
            {archived.length > 0 ? (
              <span className="rail-archived-count mono">{archived.length}</span>
            ) : null}
          </button>
          {archivedOpen ? (
            <div className="rail-archived-list">
              {archived.length === 0 ? (
                <p className="rail-empty rail-archived-empty">{t('rail.nothingArchived')}</p>
              ) : (
                archived.map((session) => (
                  <div key={session.id} className="rail-archived-row">
                    <span className="rail-archived-title" title={session.title} lang={cjkLang(session.title)}>
                      {session.title}
                    </span>
                    <button
                      type="button"
                      className="rail-archived-restore"
                      onClick={() => {
                        void restoreThread(session.id).then(() => selectThread(session.id))
                      }}
                    >
                      {t('rail.restore')}
                    </button>
                  </div>
                ))
              )}
            </div>
          ) : null}
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="rail-foot">
        <div className="rail-workspace">
          <span className="rail-workspace-icon"><Icon name="folder" size={15} /></span>
          <span className="rail-workspace-copy">
            <span className="rail-workspace-name">{config?.workspace.name ?? t('rail.workspace')}</span>
            <span className="rail-path mono" title={config?.workspace.path}>
              {config?.workspace.path ?? t('rail.notConnected')}
            </span>
          </span>
          <Button
            variant="glass"
            size="sm"
            className="rail-settings"
            onClick={() => setSettings(true)}
            icon={<Icon name="settings" />}
            aria-label={t('rail.settings')}
            title={t('rail.settings')}
          />
        </div>
      </SidebarFooter>
    </Sidebar>
  )
}
