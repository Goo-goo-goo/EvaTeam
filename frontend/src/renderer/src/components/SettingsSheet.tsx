import { useEffect, useState } from 'react'
import { Button, Modal, SegmentedControl } from 'glisse'
import { useApp, useT, type Theme } from '../store'
import type { Lang } from '../lib/i18n'
import type { ProviderList } from '../types'
import { compactNumber, homeShort } from '../lib/format'
import { Icon } from './Icons'
import { ProviderEditor } from './ProviderEditor'

function CopyPath({ text, label }: { text: string; label: string }) {
  const t = useT()
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      // The path is also visible above; failing to copy changes nothing.
    }
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }
  return (
    <Button
      variant="glass"
      size="sm"
      onClick={() => void copy()}
      icon={<Icon name={copied ? 'check' : 'copy'} />}
    >
      {copied ? t('common.copied') : label}
    </Button>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="settings-row">
      <span className="settings-label">{label}</span>
      <span className="settings-value">{children}</span>
    </div>
  )
}

export function SettingsSheet() {
  const t = useT()
  const open = useApp((state) => state.settingsOpen)
  const setSettings = useApp((state) => state.setSettings)
  const config = useApp((state) => state.config)
  const runtime = useApp((state) => state.runtime)
  const [configPath, setConfigPath] = useState('~/.evateam/config.toml')
  const providers = useApp((state) => state.providers) as ProviderList | null
  const removeProvider = useApp((state) => state.removeProvider)
  const [editing, setEditing] = useState<string | 'new' | null>(null)
  const theme = useApp((state) => state.theme)
  const setTheme = useApp((state) => state.setTheme)
  const language = useApp((state) => state.language)
  const setLanguage = useApp((state) => state.setLanguage)

  useEffect(() => {
    if (!open || !window.eva) return
    void window.eva.configPath().then(setConfigPath)
  }, [open])

  useEffect(() => {
    if (!open) setEditing(null)
  }, [open])

  return (
    <Modal
      className="settings"
      open={open}
      onOpenChange={(next) => setSettings(next)}
      title={t('settings.title')}
      size="md"
      footer={
        <>
          <CopyPath text={configPath} label={t('settings.copyPath')} />
          <Button variant="filled" onClick={() => setSettings(false)}>
            {t('common.done')}
          </Button>
        </>
      }
    >
      <div className="settings-body">
        <section className="settings-section">
          <h3>{t('settings.appearance')}</h3>
          <Row label={t('settings.theme')}>
            <SegmentedControl
              size="sm"
              aria-label={t('settings.theme')}
              value={theme}
              onValueChange={(value) => setTheme(value as Theme)}
              items={[
                { value: 'light', label: t('settings.themeLight') },
                { value: 'dark', label: t('settings.themeDark') },
                { value: 'system', label: t('settings.themeSystem') }
              ]}
            />
          </Row>
          <Row label={t('settings.language')}>
            <SegmentedControl
              size="sm"
              aria-label={t('settings.language')}
              value={language}
              onValueChange={(value) => setLanguage(value as Lang)}
              items={[
                { value: 'zh', label: '中文' },
                { value: 'en', label: 'English' }
              ]}
            />
          </Row>
        </section>

        <section className="settings-section">
          <h3>{t('settings.provider')}</h3>
          <Row label={t('settings.model')}>
            <span className="mono">{config?.provider.model ?? '—'}</span>
          </Row>
          <Row label={t('settings.adapter')}>
            <span className="mono">{config?.provider.name ?? '—'}</span>
          </Row>
          <Row label={t('settings.endpoint')}>
            <span className="mono settings-ellipsis" title={config?.provider.base_url ?? ''}>
              {config?.provider.base_url ?? t('settings.sdkDefault')}
            </span>
          </Row>
          <Row label={t('settings.inputWindow')}>
            <span className="mono">
              {config?.provider.max_input_tokens
                ? `${compactNumber(config.provider.max_input_tokens)} tokens`
                : t('common.notConfigured')}
            </span>
          </Row>
          <Row label={t('settings.outputCap')}>
            <span className="mono">
              {config?.provider.max_output_tokens
                ? `${compactNumber(config.provider.max_output_tokens)} tokens`
                : t('settings.providerDefault')}
            </span>
          </Row>
        </section>

        <section className="settings-section">
          <h3>{t('settings.providers')}</h3>
          {providers === null ? (
            <p className="settings-note">{t('settings.reading')}</p>
          ) : (
            <>
              <div className="provider-list">
                {providers.providers.length === 0 ? (
                  <p className="settings-note">{t('settings.noProvider')}</p>
                ) : (
                  providers.providers.map((provider) => (
                    <div key={provider.name} className="provider-item">
                      <div className="provider-item-main">
                        <span className="provider-item-name">
                          {provider.name}
                          {provider.is_default ? (
                            <span className="provider-badge">{t('settings.default')}</span>
                          ) : null}
                        </span>
                        <span className="provider-item-meta mono">
                          {provider.models.length === 1
                            ? t('settings.modelOne')
                            : t('settings.models', { count: provider.models.length })}
                          {' · '}
                          {provider.has_key ? t('settings.keyStored') : t('settings.noKey')}
                          {provider.base_url ? ` · ${provider.base_url}` : ''}
                        </span>
                      </div>
                      <div className="provider-item-actions">
                        <Button
                          variant="glass"
                          size="sm"
                          onClick={() => setEditing(provider.name)}
                        >
                          {t('common.edit')}
                        </Button>
                        <Button variant="glass" size="sm" onClick={() => void removeProvider(provider.name)}>
                          {t('common.remove')}
                        </Button>
                      </div>
                    </div>
                  ))
                )}
              </div>

              {editing === null ? (
                <div className="settings-actions">
                  <Button
                    variant="glass"
                    size="sm"
                    icon={<Icon name="plus" />}
                    onClick={() => setEditing('new')}
                  >
                    {t('settings.addProvider')}
                  </Button>
                </div>
              ) : (
                <ProviderEditor
                  initial={providers.providers.find((item) => item.name === editing)}
                  onDone={() => setEditing(null)}
                />
              )}
            </>
          )}
        </section>

        <section className="settings-section">
          <h3>{t('settings.workspace')}</h3>
          <Row label={t('settings.root')}>
            <span className="mono" title={config?.workspace.path}>
              {config?.workspace.path ? homeShort(config.workspace.path) : '—'}
            </span>
          </Row>
          <Row label={t('settings.branch')}>
            <span className="mono">{config?.workspace.branch ?? t('settings.notGit')}</span>
          </Row>
          <Row label={t('settings.toolPreset')}>
            <span className="mono">{config?.tools.preset ?? '—'}</span>
          </Row>
          <Row label={t('settings.tools')}>
            <span className="mono">{config?.tools.names.join(', ') ?? '—'}</span>
          </Row>
          <Row label={t('settings.sandbox')}>
            <span className="mono">{config?.sandbox.mode ?? '—'}</span>
          </Row>
          <Row label={t('settings.enforcement')}>
            <span className="mono">
              bash {config?.sandbox.bash ?? '—'} / {t('context.fileTools')} {config?.sandbox.files ?? '—'}
            </span>
          </Row>
          {window.eva ? (
            <div className="settings-actions">
              <Button
                variant="glass"
                size="sm"
                icon={<Icon name="folder" />}
                onClick={() => void window.eva?.chooseWorkspace()}
              >
                {t('settings.changeWorkspace')}
              </Button>
            </div>
          ) : null}
        </section>

        <section className="settings-section">
          <h3>{t('settings.bridge')}</h3>
          <Row label={t('settings.url')}>
            <span className="mono">{runtime?.serverUrl || '—'}</span>
          </Row>
          <Row label={t('settings.auth')}>
            <span className="mono">{runtime?.token ? t('settings.token') : t('settings.noToken')}</span>
          </Row>
          <Row label={t('settings.config')}>
            <span className="mono settings-ellipsis" title={configPath}>
              {homeShort(configPath)}
            </span>
          </Row>
          {window.eva ? (
            <div className="settings-actions">
              <Button
                variant="glass"
                size="sm"
                icon={<Icon name="external" />}
                onClick={() => void window.eva?.openConfig()}
              >
                {t('settings.openConfig')}
              </Button>
              <Button
                variant="glass"
                size="sm"
                icon={<Icon name="folder" />}
                onClick={() => void window.eva?.reveal(configPath)}
              >
                {t('settings.reveal')}
              </Button>
            </div>
          ) : null}
        </section>

        <p className="settings-note">{t('settings.note')}</p>
      </div>
    </Modal>
  )
}
