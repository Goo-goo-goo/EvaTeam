import { useEffect } from 'react'
import clsx from 'clsx'
import { Button, SidebarInset, SidebarProvider } from 'glisse'
import { applyTheme, useApp, useT } from './store'
import { ThreadRail } from './components/ThreadRail'
import { TopBar } from './components/TopBar'
import { Conversation } from './components/Conversation'
import { Composer } from './components/Composer'
import { PlanStrip } from './components/PlanStrip'
import { EvidenceRail } from './components/EvidenceRail'
import { StatusBar } from './components/StatusBar'
import { CommandPalette } from './components/CommandPalette'
import { Viewer } from './components/Viewer'
import { SettingsSheet } from './components/SettingsSheet'
import { Icon } from './components/Icons'

function Starting() {
  const t = useT()
  return (
    <div className="boot">
      <div className="boot-line" aria-hidden="true" />
      <div className="boot-inner">
        <div className="boot-brand">
          <span className="boot-eva">eva</span>
          <span className="boot-team">team</span>
        </div>
        <p className="boot-status mono">{t('boot.starting')}</p>
        <p className="boot-copy">{t('boot.copy')}</p>
        <div className="boot-progress" aria-hidden="true">
          <span />
        </div>
      </div>
    </div>
  )
}

function BridgeError({ message }: { message: string }) {
  const boot = useApp((state) => state.boot)
  const t = useT()
  return (
    <div className="boot boot-error">
      <div className="boot-line" aria-hidden="true" />
      <div className="boot-inner">
        <div className="boot-brand">
          <span className="boot-eva">eva</span>
          <span className="boot-team">team</span>
        </div>
        <h1 className="bridge-error-title">{t('boot.errorTitle')}</h1>
        <p className="boot-copy">{t('boot.errorCopy')}</p>
        <pre className="bridge-command">{`cd src
uv run python -m main --workspace ..`}</pre>
        <pre className="bridge-detail">{message}</pre>
        <div className="bridge-actions">
          <Button variant="filled" size="sm" icon={<Icon name="refresh" />} onClick={() => void boot()}>
            {t('boot.retry')}
          </Button>
          {window.eva ? (
            <Button
              variant="glass"
              size="sm"
              icon={<Icon name="folder" />}
              onClick={() => void window.eva?.chooseWorkspace()}
            >
              {t('boot.choose')}
            </Button>
          ) : null}
        </div>
        <p className="bridge-hint">{t('boot.hint')}</p>
      </div>
    </div>
  )
}

export function App() {
  const boot = useApp((state) => state.boot)
  const ready = useApp((state) => state.ready)
  const loading = useApp((state) => state.loading)
  const error = useApp((state) => state.bootError)
  const sidebarOpen = useApp((state) => state.sidebarOpen)
  const workshopOpen = useApp((state) => state.workshopOpen)
  const toggleSidebar = useApp((state) => state.toggleSidebar)
  const theme = useApp((state) => state.theme)
  const language = useApp((state) => state.language)

  useEffect(() => {
    void boot()
  }, [boot])

  // A system theme can change while the app is open; "system" means follow it.
  useEffect(() => {
    applyTheme(theme)
    if (theme !== 'system') return
    const query = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => applyTheme('system')
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [theme])

  useEffect(() => {
    document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en'
  }, [language])

  useEffect(() => {
    const compact = window.matchMedia('(max-width: 1180px)')
    const apply = () => {
      const state = useApp.getState()
      if (compact.matches && state.workshopOpen) state.toggleWorkshop()
    }
    apply()
    compact.addEventListener('change', apply)
    return () => compact.removeEventListener('change', apply)
  }, [])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const mod = event.metaKey || event.ctrlKey
      const state = useApp.getState()
      if (event.key === 'Escape') {
        if (state.paletteOpen) state.setPalette(false)
        else if (state.settingsOpen) state.setSettings(false)
        else if (state.viewer) state.closeViewer()
        else if (window.innerWidth <= 1180 && state.workshopOpen) state.toggleWorkshop()
        return
      }
      if (mod && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        state.setPalette(!state.paletteOpen)
      } else if (mod && event.key.toLowerCase() === 'n') {
        event.preventDefault()
        void state.newThread()
      } else if (mod && event.key.toLowerCase() === 'b') {
        event.preventDefault()
        // Below the provider's breakpoint the drawer owns this key.
        if (window.innerWidth > 860) toggleSidebar()
      } else if (mod && event.key.toLowerCase() === 'j') {
        event.preventDefault()
        state.toggleWorkshop()
      } else if (mod && event.key === ',') {
        event.preventDefault()
        state.setSettings(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  if (error) return <BridgeError message={error} />
  if (!ready) return <Starting />

  return (
    <div className={clsx('app-shell', !workshopOpen && 'workshop-hidden', loading && 'is-loading')}>
      <div className="ambient" data-glisse-backdrop="" aria-hidden="true">
        <span className="ambient-orb ambient-orb-one" />
        <span className="ambient-orb ambient-orb-two" />
        <span className="ambient-grid" />
      </div>
      <SidebarProvider
        className="workspace-provider"
        open={sidebarOpen}
        onOpenChange={(open) => useApp.setState({ sidebarOpen: open })}
        shortcut={false}
        breakpoint={860}
      >
        <ThreadRail />
        <SidebarInset className="workbench">
          <TopBar />
          <Conversation />
          <PlanStrip />
          <Composer />
        </SidebarInset>
        <EvidenceRail />
      </SidebarProvider>
      <StatusBar />
      <CommandPalette />
      <Viewer />
      <SettingsSheet />
    </div>
  )
}
