import { create } from 'zustand'
import { ApiClient, resolveRuntime } from './lib/api'
import { applyEvent, emptyThread, threadFromDetail, titleFromText } from './lib/conversation'
import { detectLanguage, translate, type Lang, type TKey } from './lib/i18n'
import {
  demoBootstrap,
  demoChanges,
  demoConfig,
  demoDiffs,
  demoFiles,
  demoThreads,
  demoTree
} from './lib/demo'
import type {
  Changes,
  Config,
  DiffPreview,
  EvaRuntime,
  FilePreview,
  RightTab,
  ModelRef,
  ModelOption,
  ProviderInput,
  UploadRef,
  ProviderList,
  SessionSummary,
  Thread,
  ThreadItem,
  TreeNode,
  ViewerState,
  WorkspaceList
} from './types'

let client: ApiClient | null = null
let controller: AbortController | null = null

export type Theme = 'light' | 'dark' | 'system'

const THEME_KEY = 'evateam.theme'
const LANG_KEY = 'evateam.language'

function storedTheme(): Theme {
  if (typeof localStorage === 'undefined') return 'system'
  const value = localStorage.getItem(THEME_KEY)
  return value === 'light' || value === 'dark' || value === 'system' ? value : 'system'
}

function storedLanguage(): Lang {
  if (typeof localStorage === 'undefined') return 'en'
  const value = localStorage.getItem(LANG_KEY)
  return value === 'zh' || value === 'en' ? value : detectLanguage()
}

/** Push the theme choice onto the document, resolving "system" here. */
export function applyTheme(theme: Theme): void {
  if (typeof document === 'undefined') return
  const dark =
    theme === 'dark' ||
    (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
  document.documentElement.dataset.themeChoice = theme
}

function demoEnabled(): boolean {
  if (typeof window === 'undefined') return false
  return (
    new URLSearchParams(window.location.search).has('demo') ||
    import.meta.env.VITE_DEMO === '1'
  )
}

function messageOf(error: unknown): string {
  if (error instanceof Error) return error.message
  return String(error)
}

function summaryFor(thread: Thread): SessionSummary {
  return {
    id: thread.id,
    title: thread.title,
    preview:
      thread.items.find((item) => item.kind === 'user')?.kind === 'user'
        ? (thread.items.find((item) => item.kind === 'user') as { text: string }).text
        : '',
    created_at: thread.createdAt ?? new Date().toISOString(),
    updated_at: new Date().toISOString(),
    status: thread.status === 'running' ? 'running' : thread.status === 'failed' ? 'failed' : 'idle',
    messages: thread.items.length,
    archived: false
  }
}

function patchThread(
  threads: Record<string, Thread>,
  id: string,
  patch: (thread: Thread) => Thread
): Record<string, Thread> {
  const thread = threads[id]
  if (!thread) return threads
  return { ...threads, [id]: patch(thread) }
}

interface AppStore {
  ready: boolean
  loading: boolean
  bootError: string | null
  demo: boolean
  runtime: EvaRuntime | null
  config: Config | null
  sessions: SessionSummary[]
  threads: Record<string, Thread>
  activeId: string | null
  threadLoading: boolean
  tree: TreeNode | null
  changes: Changes | null
  treeOpen: boolean
  sidebarOpen: boolean
  workshopOpen: boolean
  rightTab: RightTab
  paletteOpen: boolean
  settingsOpen: boolean
  viewer: ViewerState | null
  collapsedDirs: Record<string, boolean>
  composerSeed: { text: string; nonce: number }
  workspaces: WorkspaceList | null
  workspaceMenuOpen: boolean
  workspaceError: string | null
  archived: SessionSummary[]
  archivedOpen: boolean
  providers: ProviderList | null
  currentModel: ModelRef | null
  modelMenuOpen: boolean
  language: Lang
  theme: Theme

  boot: () => Promise<void>
  newThread: () => Promise<void>
  selectThread: (id: string) => Promise<void>
  send: (text: string, images?: { ref: UploadRef; preview: string }[]) => Promise<void>
  stop: () => void
  seedComposer: (text: string) => void
  refreshWorkspace: () => Promise<void>
  refreshSessions: () => Promise<void>
  setRightTab: (tab: RightTab) => void
  toggleSidebar: () => void
  toggleWorkshop: () => void
  setPalette: (open: boolean) => void
  setSettings: (open: boolean) => void
  refreshWorkspaces: () => Promise<void>
  addWorkspace: () => Promise<void>
  selectWorkspace: (path: string) => Promise<void>
  forgetWorkspace: (path: string) => Promise<void>
  setWorkspaceMenu: (open: boolean) => void
  loadArchived: () => Promise<void>
  archiveThread: (id: string) => Promise<void>
  restoreThread: (id: string) => Promise<void>
  setArchivedOpen: (open: boolean) => void
  loadProviders: () => Promise<void>
  saveProvider: (body: ProviderInput) => Promise<void>
  removeProvider: (name: string) => Promise<void>
  saveModel: (ref: ModelRef) => Promise<void>
  setModelMenu: (open: boolean) => void
  setLanguage: (language: Lang) => void
  setTheme: (theme: Theme) => void
  openFile: (path: string) => Promise<void>
  openDiff: (path: string) => Promise<void>
  closeViewer: () => void
  toggleDir: (path: string) => void
}

export const useApp = create<AppStore>((set, get) => ({
  ready: false,
  loading: false,
  bootError: null,
  demo: false,
  runtime: null,
  config: null,
  sessions: [],
  threads: {},
  activeId: null,
  threadLoading: false,
  tree: null,
  changes: null,
  treeOpen: true,
  sidebarOpen: typeof window === 'undefined' || window.innerWidth > 860,
  workshopOpen: typeof window === 'undefined' || window.innerWidth > 1180,
  rightTab: 'files',
  paletteOpen: false,
  settingsOpen: false,
  viewer: null,
  collapsedDirs: {},
  composerSeed: { text: '', nonce: 0 },
  workspaces: null,
  workspaceMenuOpen: false,
  workspaceError: null,
  archived: [],
  archivedOpen: false,
  providers: null,
  currentModel: null,
  modelMenuOpen: false,
  language: storedLanguage(),
  theme: storedTheme(),

  boot: async () => {
    if (get().loading || get().ready) return
    const demo = demoEnabled()
    set({ loading: true, bootError: null, demo })
    try {
      if (demo) {
        const demoModel: ModelOption = {
          provider: demoConfig.provider.name,
          name: demoConfig.provider.model,
          max_input_tokens: demoConfig.provider.max_input_tokens,
          max_output_tokens: demoConfig.provider.max_output_tokens
        }
        set({
          ready: true,
          loading: false,
          runtime: {
            serverUrl: '',
            token: '',
            workspace: demoBootstrap.workspace.path,
            platform: 'demo',
            version: '0.2.0'
          },
          config: demoConfig,
          sessions: demoBootstrap.sessions,
          tree: demoTree,
          changes: demoChanges,
          treeOpen: true,
          rightTab: 'files',
          providers: {
            providers: [
              {
                name: demoModel.provider,
                base_url: demoConfig.provider.base_url,
                default_model: demoModel.name,
                models: [demoModel],
                has_key: true,
                is_default: true
              }
            ],
            model_options: [demoModel]
          },
          currentModel: { provider: demoModel.provider, model: demoModel.name }
        })
        await get().refreshWorkspace()
        const first = demoBootstrap.sessions[0]
        if (first) await get().selectThread(first.id)
        return
      }

      const runtime = await resolveRuntime()
      client = new ApiClient(runtime)
      const bootstrap = await client.bootstrap()
      set({
        ready: true,
        loading: false,
        runtime,
        config: {
          workspace: bootstrap.workspace,
          provider: bootstrap.provider,
          tools: bootstrap.tools,
          sandbox: bootstrap.sandbox
        },
        sessions: bootstrap.sessions
      })
      await get().refreshWorkspaces()
      await get().loadProviders()
      void get().loadArchived()
      await get().refreshWorkspace()
      const first = bootstrap.sessions[0]
      if (first) {
        await get().selectThread(first.id)
      } else {
        await get().newThread()
      }
    } catch (error) {
      set({ loading: false, bootError: messageOf(error) })
    }
  },

  newThread: async () => {
    if (get().demo) {
      const current = get().activeId ? get().threads[get().activeId as string] : null
      if (current && current.items.length === 0) return
      const id = `demo-draft-${Date.now()}`
      const thread = emptyThread(id, translate(get().language, 'rail.newThread'))
      set((state) => ({
        threads: { ...state.threads, [id]: thread },
        sessions: [summaryFor(thread), ...state.sessions],
        activeId: id,
        paletteOpen: false,
        sidebarOpen: window.innerWidth > 860 ? state.sidebarOpen : false
      }))
      return
    }
    if (!client) return
    const current = get().activeId ? get().threads[get().activeId as string] : null
    if (current && current.items.length === 0) return
    try {
      const summary = await client.createSession()
      const thread = emptyThread(summary.id, translate(get().language, 'rail.newThread'))
      set((state) => ({
        threads: { ...state.threads, [summary.id]: thread },
        sessions: [summary, ...state.sessions],
        activeId: summary.id,
        paletteOpen: false,
        sidebarOpen: window.innerWidth > 860 ? state.sidebarOpen : false
      }))
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  selectThread: async (id) => {
    set((state) => {
      const summary = state.sessions.find((session) => session.id === id)
      const existing =
        state.threads[id] ?? emptyThread(id, summary?.title ?? translate(state.language, 'rail.newThread'))
      return {
        activeId: id,
        threads: { ...state.threads, [id]: existing },
        paletteOpen: false,
        viewer: null,
        sidebarOpen: window.innerWidth > 860 ? state.sidebarOpen : false
      }
    })

    if (get().demo) {
      const thread = demoThreads[id]
      if (thread) set((state) => ({ threads: { ...state.threads, [id]: thread } }))
      return
    }

    if (!client) return
    const cached = get().threads[id]
    if (cached && !cached.draft && cached.items.length > 0) {
      return
    }
    set({ threadLoading: true })
    try {
      const detail = await client.session(id)
      {
        const fallback = get().config
        set({
          currentModel:
            detail.model ??
            (fallback
              ? { provider: fallback.provider.name, model: fallback.provider.model }
              : null)
        })
      }
      const thread = threadFromDetail(detail)
      if (detail.running) {
        thread.items.push({
          kind: 'notice',
          id: `notice-restart-${id}`,
          text: translate(get().language, 'notice.restart')
        })
      }
      set((state) => ({ threads: { ...state.threads, [id]: thread } }))
    } catch (error) {
      set((state) => ({
        threads: patchThread(state.threads, id, (thread) => ({
          ...thread,
          items: [
            ...thread.items,
            {
              kind: 'error',
              id: `load-error-${Date.now()}`,
              message: messageOf(error)
            }
          ]
        }))
      }))
    } finally {
      set({ threadLoading: false })
    }
  },

  send: async (text, images) => {
    const value = text.trim()
    const attachments = images ?? []
    const pendingRefs: UploadRef[] = attachments.map((item) => item.ref)
    if (!value && attachments.length === 0) return
    let id = get().activeId
    if (!id) {
      await get().newThread()
      id = get().activeId
    }
    if (!id) return

    const existing = get().threads[id]
    if (!existing || existing.status === 'running') return
    const title =
      existing.items.length === 0
        ? titleFromText(value || attachments[0]?.ref.path.split('/').pop() || 'Image')
        : existing.title
    const userItem: ThreadItem = {
      kind: 'user',
      id: `user-${Date.now()}`,
      text: value,
      at: Date.now(),
      images: attachments.map((item) => item.preview)
    }

    set((state) => {
      const threads = patchThread(state.threads, id as string, (thread) => ({
        ...thread,
        title,
        items: [...thread.items, userItem],
        status: 'running',
        startedAt: Date.now(),
        elapsedMs: undefined,
        draft: false
      }))
      const sessions = state.sessions.map((session) =>
        session.id === id
          ? {
              ...session,
              title,
              status: 'running',
              updated_at: new Date().toISOString()
            }
          : session
      )
      return { threads, sessions, paletteOpen: false }
    })

    if (get().demo) {
      set((state) => ({
        threads: patchThread(state.threads, id as string, (thread) => ({
          ...thread,
          status: 'idle',
          elapsedMs: 0,
          items: [
            ...thread.items,
            {
              kind: 'notice',
              id: `notice-demo-${Date.now()}`,
              text: translate(get().language, 'notice.demo')
            }
          ]
        }))
      }))
      return
    }

    if (!client) return
    controller = new AbortController()
    let sawEvent = false
    try {
      const refs: UploadRef[] = pendingRefs
      for await (const event of client.run(id, value, refs, controller.signal)) {
        sawEvent = true
        set((state) => ({
          threads: patchThread(state.threads, id as string, (thread) =>
            applyEvent(thread, event)
          )
        }))
      }
      if (!sawEvent) {
        set((state) => ({
          threads: patchThread(state.threads, id as string, (thread) => ({
            ...thread,
            status: 'idle',
            items: [
              ...thread.items,
              {
                kind: 'notice',
                id: `empty-${Date.now()}`,
                text: translate(get().language, 'notice.emptyRun')
              }
            ]
          }))
        }))
      }
    } catch (error) {
      const aborted = error instanceof DOMException && error.name === 'AbortError'
      set((state) => ({
        threads: patchThread(state.threads, id as string, (thread) => ({
          ...thread,
          status: aborted ? 'stopped' : 'failed',
          items: [
            ...thread.items.map((item) =>
              item.kind === 'assistant' || item.kind === 'reasoning'
                ? { ...item, streaming: false }
                : item
            ),
            ...(aborted
              ? [
                  {
                    kind: 'notice' as const,
                    id: `notice-stop-${Date.now()}`,
                    text: translate(get().language, 'notice.stoppedShort')
                  }
                ]
              : [
                  {
                    kind: 'error' as const,
                    id: `stream-error-${Date.now()}`,
                    message: messageOf(error)
                  }
                ])
          ]
        }))
      }))
    } finally {
      controller = null
      const thread = get().threads[id]
      if (thread?.status === 'running') {
        set((state) => ({
          threads: patchThread(state.threads, id as string, (current) => ({
            ...current,
            status: 'idle'
          }))
        }))
      }
      const finalStatus = get().threads[id]?.status
      set((state) => ({
        threads: patchThread(state.threads, id as string, (current) => ({
          ...current,
          draft: false
        })),
        sessions: state.sessions.map((session) =>
          session.id === id
            ? {
                ...session,
                status:
                  finalStatus === 'failed'
                    ? 'failed'
                    : finalStatus === 'running'
                      ? 'running'
                      : 'idle'
              }
            : session
        )
      }))
      void get().refreshSessions()
      void get().refreshWorkspace()
    }
  },

  stop: () => {
    const id = get().activeId
    if (!id) return
    const thread = get().threads[id]
    if (!thread || thread.status !== 'running') return
    controller?.abort()
    if (client) void client.stop(id)
    set((state) => ({
      threads: patchThread(state.threads, id, (current) => ({
        ...current,
        status: 'stopped',
        items: current.items.map((item) =>
          item.kind === 'assistant' || item.kind === 'reasoning'
            ? { ...item, streaming: false }
            : item
        )
      }))
    }))
  },

  refreshWorkspace: async () => {
    if (get().demo) {
      set({ tree: demoTree, changes: demoChanges, treeOpen: true })
      return
    }
    if (!client) return
    try {
      const [tree, changes] = await Promise.all([client.tree('', 4), client.changes()])
      set((state) => ({
        tree: tree.root,
        changes,
        config: state.config
          ? {
              ...state.config,
              workspace: {
                ...state.config.workspace,
                branch: changes.branch,
                dirty: changes.files.length > 0,
                changes: changes.files.length
              }
            }
          : state.config
      }))
    } catch {
      // A workspace probe is advisory; the conversation must keep working.
    }
  },

  refreshSessions: async () => {
    if (get().demo || !client) return
    try {
      const sessions = await client.sessions()
      if (sessions.length > 0) set({ sessions })
    } catch {
      // The conversation is still usable with the summary we have.
    }
  },

  seedComposer: (text) =>
    set((state) => ({
      composerSeed: { text, nonce: state.composerSeed.nonce + 1 }
    })),

  setRightTab: (tab) => set({ rightTab: tab }),
  toggleSidebar: () => set((state) => ({ sidebarOpen: !state.sidebarOpen })),
  toggleWorkshop: () => set((state) => ({ workshopOpen: !state.workshopOpen })),
  setPalette: (open) => set({ paletteOpen: open }),
  setSettings: (open) => set({ settingsOpen: open }),

  refreshWorkspaces: async () => {
    if (!window.eva) return
    try {
      set({ workspaces: await window.eva.workspaces(), workspaceError: null })
    } catch (error) {
      set({ workspaceError: messageOf(error) })
    }
  },

  addWorkspace: async () => {
    if (!window.eva) return
    try {
      // The main process replies only after the bridge is up on the new folder;
      // it reloads this renderer immediately afterwards.
      await window.eva.chooseWorkspace()
    } catch (error) {
      set({ workspaceError: messageOf(error) })
    }
  },

  selectWorkspace: async (path) => {
    if (!window.eva) return
    if (path === get().workspaces?.current) {
      set({ workspaceMenuOpen: false })
      return
    }
    try {
      await window.eva.switchWorkspace(path)
    } catch (error) {
      set({ workspaceError: messageOf(error) })
    }
  },

  forgetWorkspace: async (path) => {
    if (!window.eva) return
    try {
      set({ workspaces: await window.eva.forgetWorkspace(path), workspaceError: null })
    } catch (error) {
      set({ workspaceError: messageOf(error) })
    }
  },

  setWorkspaceMenu: (open) => set({ workspaceMenuOpen: open, workspaceError: null }),

  loadProviders: async () => {
    if (!client) return
    try {
      const providers = await client.providers()
      set({ providers })
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  setModelMenu: (open) => set({ modelMenuOpen: open }),

  setLanguage: (language) => {
    if (typeof localStorage !== 'undefined') localStorage.setItem(LANG_KEY, language)
    if (typeof document !== 'undefined') {
      document.documentElement.lang = language === 'zh' ? 'zh-CN' : 'en'
    }
    set({ language })
  },

  setTheme: (theme) => {
    if (typeof localStorage !== 'undefined') localStorage.setItem(THEME_KEY, theme)
    applyTheme(theme)
    set({ theme })
  },

  saveProvider: async (body) => {
    if (!client) return
    set({ providers: await client.putProvider(body) })
  },

  removeProvider: async (name) => {
    if (!client) return
    set({ providers: await client.deleteProvider(name) })
  },

  saveModel: async (ref) => {
    if (!client) return
    const state = get()
    let id = state.activeId
    try {
      // A thread that has not run yet has no log to record the choice in, so the
      // selection waits for the session to exist. Creating a draft is enough:
      // the run materialises it, the same way the first message does.
      if (!id) {
        const summary = await client.createSession()
        id = summary.id
        set((current) => ({
          sessions: [summary, ...current.sessions],
          activeId: id,
          threads: {
            ...current.threads,
            [summary.id]: emptyThread(summary.id, translate(current.language, 'rail.newThread'))
          }
        }))
      }
      await client.setModel(id, ref)
      set({
        currentModel: ref,
        modelMenuOpen: false,
        config: state.config
          ? {
              ...state.config,
              provider: {
                ...state.config.provider,
                name: ref.provider,
                model: ref.model
              }
            }
          : state.config
      })
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  setArchivedOpen: (open) => {
    set({ archivedOpen: open })
    if (open) void get().loadArchived()
  },

  loadArchived: async () => {
    if (!client) return
    try {
      set({ archived: await client.sessions(true) })
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  archiveThread: async (id) => {
    if (!client) return
    try {
      await client.archiveSession(id)
      set((state) => {
        const remaining = state.sessions.filter((session) => session.id !== id)
        const threads = { ...state.threads }
        delete threads[id]
        // Archiving the open thread leaves the window pointed at nothing.
        const nextId =
          state.activeId === id ? (remaining[0]?.id ?? null) : state.activeId
        return {
          sessions: remaining,
          threads,
          activeId: nextId,
          viewer: state.activeId === id ? null : state.viewer
        }
      })
      if (get().archivedOpen) await get().loadArchived()
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  restoreThread: async (id) => {
    if (!client) return
    try {
      const summary = await client.unarchiveSession(id)
      set((state) => ({
        archived: state.archived.filter((session) => session.id !== id),
        sessions: [summary, ...state.sessions]
      }))
    } catch (error) {
      set({ bootError: messageOf(error) })
    }
  },

  openFile: async (path) => {
    set({ viewer: { kind: 'file', path, loading: true } })
    if (get().demo) {
      const content =
        demoFiles[path] ?? `// Preview fixture\n// ${path}\n\n// This file is not included in the preview data.\n`
      set({ viewer: { kind: 'file', path, loading: false, content, language: 'text', truncated: false } })
      return
    }
    if (!client) return
    try {
      const file: FilePreview = await client.file(path)
      set({
        viewer: {
          kind: 'file',
          path,
          loading: false,
          content: file.content,
          language: file.language,
          truncated: file.truncated
        }
      })
    } catch (error) {
      set({ viewer: { kind: 'file', path, loading: false, error: messageOf(error) } })
    }
  },

  openDiff: async (path) => {
    set({ viewer: { kind: 'diff', path, loading: true } })
    if (get().demo) {
      const patch =
        demoDiffs[path] ??
        `diff --git a/${path} b/${path}\nnew file mode 100644\n--- /dev/null\n+++ b/${path}\n@@ -0,0 +1,3 @@\n+Preview fixture\n+${path}\n+No patch recorded for this file.\n`
      set({ viewer: { kind: 'diff', path, loading: false, patch } })
      return
    }
    if (!client) return
    try {
      const diff: DiffPreview = await client.diff(path)
      set({ viewer: { kind: 'diff', path, loading: false, patch: diff.patch } })
    } catch (error) {
      set({ viewer: { kind: 'diff', path, loading: false, error: messageOf(error) } })
    }
  },

  closeViewer: () => set({ viewer: null }),
  toggleDir: (path) =>
    set((state) => ({
      collapsedDirs: { ...state.collapsedDirs, [path]: !state.collapsedDirs[path] }
    }))
}))

// -- selectors ------------------------------------------------------------- //

export function useActiveThread(): Thread | null {
  return useApp((state) => (state.activeId ? state.threads[state.activeId] ?? null : null))
}

/** The dictionary bound to the current language. */
export function useT(): (key: TKey, vars?: Record<string, string | number>) => string {
  const language = useApp((state) => state.language)
  return (key, vars) => translate(language, key, vars)
}
