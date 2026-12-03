import { useEffect, useMemo, useRef, useState } from 'react'
import clsx from 'clsx'
import { Glass, SearchField } from 'glisse'
import { useApp, useT } from '../store'
import { relativeTime } from '../lib/format'
import { Icon, type IconName } from './Icons'
import { Kbd } from './Primitives'

interface Command {
  id: string
  label: string
  group: string
  detail?: string
  hint?: string
  icon: IconName
  keywords?: string
  run: () => void | Promise<void>
}

export function CommandPalette() {
  const t = useT()
  const language = useApp((state) => state.language)
  const open = useApp((state) => state.paletteOpen)
  const setPalette = useApp((state) => state.setPalette)
  const sessions = useApp((state) => state.sessions)
  const selectThread = useApp((state) => state.selectThread)
  const newThread = useApp((state) => state.newThread)
  const toggleSidebar = useApp((state) => state.toggleSidebar)
  const toggleWorkshop = useApp((state) => state.toggleWorkshop)
  const setSettings = useApp((state) => state.setSettings)
  const refreshWorkspace = useApp((state) => state.refreshWorkspace)
  const config = useApp((state) => state.config)
  const [query, setQuery] = useState('')
  const [selected, setSelected] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)

  const commands = useMemo<Command[]>(() => {
    const actions: Command[] = [
      {
        id: 'new-thread',
        label: t('palette.newThread'),
        group: t('palette.actions'),
        hint: '⌘N',
        icon: 'plus',
        run: () => newThread()
      },
      {
        id: 'toggle-threads',
        label: t('palette.toggleThreads'),
        group: t('palette.actions'),
        hint: '⌘B',
        icon: 'sidebar',
        run: () => toggleSidebar()
      },
      {
        id: 'toggle-workshop',
        label: t('palette.toggleWorkshop'),
        group: t('palette.actions'),
        hint: '⌘J',
        icon: 'panel',
        run: () => toggleWorkshop()
      },
      {
        id: 'refresh',
        label: t('palette.refresh'),
        group: t('palette.actions'),
        icon: 'refresh',
        keywords: 'tree changes git',
        run: () => refreshWorkspace()
      },
      {
        id: 'settings',
        label: t('palette.settings'),
        group: t('palette.actions'),
        hint: '⌘,',
        icon: 'settings',
        keywords: 'model provider sandbox appearance theme language',
        run: () => setSettings(true)
      }
    ]

    const threads: Command[] = sessions.map((session) => ({
      id: `thread:${session.id}`,
      label: session.title,
      group: t('palette.threads'),
      detail: relativeTime(session.updated_at, language),
      icon: 'clock',
      keywords: session.preview,
      run: () => selectThread(session.id)
    }))

    const runtime: Command[] = []
    if (config) {
      runtime.push({
        id: 'model',
        label: config.provider.model,
        group: t('palette.runtime'),
        detail: config.provider.name,
        icon: 'spark',
        run: () => setSettings(true)
      })
      runtime.push({
        id: 'sandbox',
        label: config.sandbox.mode,
        group: t('palette.runtime'),
        detail: config.tools.preset,
        icon: 'lock',
        run: () => setSettings(true)
      })
    }
    if (window.eva) {
      runtime.push({
        id: 'choose-workspace',
        label: t('palette.openWorkspace'),
        group: t('palette.runtime'),
        detail: config?.workspace.name,
        icon: 'folder',
        run: async () => {
          await window.eva?.chooseWorkspace()
        }
      })
      runtime.push({
        id: 'open-config',
        label: t('palette.openConfig'),
        group: t('palette.runtime'),
        icon: 'external',
        run: async () => {
          await window.eva?.openConfig()
        }
      })
      runtime.push({
        id: 'reveal',
        label: t('palette.reveal'),
        group: t('palette.runtime'),
        icon: 'folder',
        run: async () => {
          const path = config?.workspace.path
          if (path) await window.eva?.reveal(path)
        }
      })
    } else {
      runtime.push({
        id: 'copy-config',
        label: t('palette.copyConfig'),
        group: t('palette.runtime'),
        detail: '~/.evateam/config.toml',
        icon: 'copy',
        run: async () => {
          await navigator.clipboard.writeText('~/.evateam/config.toml')
        }
      })
    }
    return [...actions, ...threads, ...runtime]
  }, [
    config,
    language,
    newThread,
    refreshWorkspace,
    selectThread,
    sessions,
    setSettings,
    t,
    toggleSidebar,
    toggleWorkshop
  ])

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) return commands
    return commands.filter((command) =>
      `${command.label} ${command.detail ?? ''} ${command.keywords ?? ''}`
        .toLowerCase()
        .includes(needle)
    )
  }, [commands, query])

  const groups = useMemo(() => {
    const map = new Map<string, Command[]>()
    for (const command of filtered) {
      const bucket = map.get(command.group) ?? []
      bucket.push(command)
      map.set(command.group, bucket)
    }
    return [...map.entries()]
  }, [filtered])

  useEffect(() => {
    if (!open) return
    setQuery('')
    setSelected(0)
    const timer = window.setTimeout(() => input.current?.focus(), 30)
    return () => window.clearTimeout(timer)
  }, [open])

  useEffect(() => {
    setSelected(0)
  }, [query])

  useEffect(() => {
    if (!open) return
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        setPalette(false)
      } else if (event.key === 'ArrowDown') {
        event.preventDefault()
        setSelected((value) => Math.min(filtered.length - 1, value + 1))
      } else if (event.key === 'ArrowUp') {
        event.preventDefault()
        setSelected((value) => Math.max(0, value - 1))
      } else if (event.key === 'Enter') {
        event.preventDefault()
        const command = filtered[selected]
        if (command) {
          setPalette(false)
          void command.run()
        }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [filtered, open, selected, setPalette])

  useEffect(() => {
    const element = list.current?.querySelector<HTMLElement>('.palette-row.is-selected')
    element?.scrollIntoView({ block: 'nearest' })
  }, [selected])

  if (!open) return null

  let index = -1

  return (
    <div
      className="overlay palette-overlay"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) setPalette(false)
      }}
    >
      <Glass
        variant="regular"
        className="palette"
        role="dialog"
        aria-modal="true"
        aria-label={t('palette.label')}
      >
        <div className="palette-search">
          <SearchField
            ref={input}
            value={query}
            onValueChange={setQuery}
            placeholder={t('palette.search')}
            aria-label={t('palette.search')}
            trailing={<Kbd>esc</Kbd>}
          />
        </div>
        <div className="palette-list" ref={list}>
          {filtered.length === 0 ? (
            <div className="palette-empty">
              <Icon name="search" size={18} />
              <p>{t('palette.nothing', { query })}</p>
              <span className="mono">{t('palette.nothingHint')}</span>
            </div>
          ) : (
            groups.map(([group, commandsInGroup]) => (
              <section className="palette-group" key={group}>
                <h3>{group}</h3>
                {commandsInGroup.map((command) => {
                  index += 1
                  const isSelected = index === selected
                  return (
                    <button
                      key={command.id}
                      type="button"
                      className={clsx('palette-row', isSelected && 'is-selected')}
                      onMouseEnter={() => setSelected(filtered.indexOf(command))}
                      onClick={() => {
                        setPalette(false)
                        void command.run()
                      }}
                    >
                      <span className="palette-icon">
                        <Icon name={command.icon} size={14} />
                      </span>
                      <span className="palette-label">{command.label}</span>
                      {command.detail ? <span className="palette-detail mono">{command.detail}</span> : null}
                      {command.hint ? <Kbd>{command.hint}</Kbd> : null}
                    </button>
                  )
                })}
              </section>
            ))
          )}
        </div>
        <div className="palette-foot">
          <span>
            <Kbd>↑</Kbd>
            <Kbd>↓</Kbd> {t('palette.navigate')}
          </span>
          <span>
            <Kbd>↵</Kbd> {t('palette.run')}
          </span>
          <span className="palette-foot-note">{t('palette.footer')}</span>
        </div>
      </Glass>
    </div>
  )
}
