import { app, BrowserWindow, dialog, ipcMain, shell } from 'electron'
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomUUID } from 'node:crypto'
import {
  chmodSync,
  existsSync,
  mkdirSync,
  readFileSync,
  statSync,
  writeFileSync
} from 'node:fs'
import path from 'node:path'
import os from 'node:os'

const isDev = !app.isPackaged
const token = randomUUID()
const hasInstanceLock = app.requestSingleInstanceLock()

if (!hasInstanceLock) {
  // A second copy would fight the first over the same session logs. Focus the
  // existing window instead.
  app.quit()
}

let mainWindow: BrowserWindow | null = null
let server: ChildProcessWithoutNullStreams | null = null
let serverUrl: string | null = null
let starting: Promise<string> | null = null
let workspaceRoot = ''
let serverGeneration = 0

function iconPath(): string {
  return isDev
    ? path.join(app.getAppPath(), 'resources', 'icon.png')
    : path.join(process.resourcesPath, 'icon.png')
}

function bundledServerPath(): string {
  return path.join(process.resourcesPath, 'backend', 'evateam-server')
}

function bundledTokenCache(): string {
  return path.join(process.resourcesPath, 'tiktoken-cache')
}

// --------------------------------------------------------------------------- //
// Workspace selection
// --------------------------------------------------------------------------- //

function isDirectory(candidate: string): boolean {
  try {
    return statSync(candidate).isDirectory()
  } catch {
    return false
  }
}

interface WorkspaceEntry {
  path: string
  name: string
  openedAt: string
}

interface WorkspaceIndex {
  current: string | null
  recent: WorkspaceEntry[]
}

//: An entry shown to the renderer. ``available`` is computed on demand: a folder
//: on an unmounted volume is still remembered, it just cannot be opened now.
interface WorkspaceView extends WorkspaceEntry {
  available: boolean
}

function workspacesFile(): string {
  return path.join(app.getPath('userData'), 'workspaces.json')
}

function legacyWorkspaceFile(): string {
  return path.join(app.getPath('userData'), 'workspace.txt')
}

function readIndex(): WorkspaceIndex {
  try {
    const parsed = JSON.parse(readFileSync(workspacesFile(), 'utf8')) as Partial<WorkspaceIndex>
    const recent = Array.isArray(parsed.recent)
      ? parsed.recent.filter(
          (entry): entry is WorkspaceEntry =>
            !!entry &&
            typeof entry === 'object' &&
            typeof entry.path === 'string' &&
            typeof entry.name === 'string' &&
            typeof entry.openedAt === 'string'
        )
      : []
    const current =
      typeof parsed.current === 'string' ? parsed.current : (recent[0]?.path ?? null)
    return { current, recent }
  } catch {
    return readLegacyIndex()
  }
}

//: The first launch after the list existed read a single path from
//: ``workspace.txt``. Seed the list from it rather than making the user pick again.
function readLegacyIndex(): WorkspaceIndex {
  const index: WorkspaceIndex = { current: null, recent: [] }
  try {
    const value = readFileSync(legacyWorkspaceFile(), 'utf8').trim()
    const resolved = value ? path.resolve(value) : ''
    if (resolved && isDirectory(resolved)) {
      index.current = resolved
      index.recent = [
        {
          path: resolved,
          name: path.basename(resolved) || resolved,
          openedAt: new Date().toISOString()
        }
      ]
    }
  } catch {
    // No legacy file: a first run, not an error.
  }
  return index
}

function writeIndex(index: WorkspaceIndex): void {
  try {
    mkdirSync(app.getPath('userData'), { recursive: true })
    writeFileSync(workspacesFile(), `${JSON.stringify(index, null, 2)}\n`, 'utf8')
  } catch {
    // A read-only userData directory should not stop the app; the next launch
    // simply asks again.
  }
}

function indexView(index: WorkspaceIndex): { current: string | null; recent: WorkspaceView[] } {
  return {
    current: index.current,
    recent: index.recent.map((entry) => ({ ...entry, available: isDirectory(entry.path) }))
  }
}

function rememberWorkspace(root: string): WorkspaceIndex {
  const index = readIndex()
  const entry: WorkspaceEntry = {
    path: root,
    name: path.basename(root) || root,
    openedAt: new Date().toISOString()
  }
  index.recent = [entry, ...index.recent.filter((item) => item.path !== root)].slice(0, 12)
  index.current = root
  writeIndex(index)
  return index
}

function forgetWorkspace(root: string): WorkspaceIndex {
  const index = readIndex()
  index.recent = index.recent.filter((item) => item.path !== root)
  if (index.current === root) index.current = index.recent[0]?.path ?? null
  writeIndex(index)
  return index
}

async function pickWorkspace(): Promise<string | null> {
  const options: Electron.OpenDialogOptions = {
    title: 'Choose an EvaTeam workspace',
    message: 'EvaTeam works in one folder at a time.',
    buttonLabel: 'Open workspace',
    defaultPath: app.getPath('documents'),
    properties: ['openDirectory', 'createDirectory']
  }
  const result = mainWindow
    ? await dialog.showOpenDialog(mainWindow, options)
    : await dialog.showOpenDialog(options)
  if (result.canceled || !result.filePaths[0]) return null
  const root = path.resolve(result.filePaths[0])
  return isDirectory(root) ? root : null
}

async function resolveWorkspace(explicit?: string): Promise<string> {
  if (explicit) return explicit

  const fromEnvironment = process.env.EVATEAM_WORKSPACE
  if (fromEnvironment) {
    const root = path.resolve(fromEnvironment)
    if (isDirectory(root)) {
      rememberWorkspace(root)
      return root
    }
  }

  const remembered = readIndex().current
  if (remembered && isDirectory(remembered)) return remembered

  if (isDev) {
    const candidates = [
      path.resolve(app.getAppPath(), '..'),
      process.cwd(),
      path.resolve(process.cwd(), '..')
    ]
    for (const candidate of candidates) {
      if (existsSync(path.join(candidate, 'src', 'main.py'))) {
        rememberWorkspace(candidate)
        return candidate
      }
    }
  }

  const chosen = await pickWorkspace()
  if (!chosen) {
    throw new Error(
      'No workspace was chosen. Pick a folder for EvaTeam to work in and try again.'
    )
  }
  rememberWorkspace(chosen)
  return chosen
}

// --------------------------------------------------------------------------- //
// Backend process
// --------------------------------------------------------------------------- //

function pythonExecutable(root: string): string {
  const venv =
    process.platform === 'win32'
      ? path.join(root, '.venv', 'Scripts', 'python.exe')
      : path.join(root, '.venv', 'bin', 'python')
  if (existsSync(venv)) return venv
  return process.env.EVATEAM_PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
}

interface BackendCommand {
  command: string
  args: string[]
  cwd: string
  env: NodeJS.ProcessEnv
}

function backendCommand(root: string): BackendCommand {
  if (!isDev) {
    const command = bundledServerPath()
    if (!existsSync(command)) {
      throw new Error(
        `The bundled backend is missing at ${command}. Rebuild the app with pnpm dist.`
      )
    }
    try {
      chmodSync(command, 0o755)
    } catch {
      // The file is normally already executable; a failed chmod will surface
      // as a spawn error with a better message.
    }
    return {
      command,
      args: ['--workspace', root, '--port', '0', '--token', token],
      cwd: root,
      env: {
        ...process.env,
        TIKTOKEN_CACHE_DIR: bundledTokenCache(),
        PYTHONUNBUFFERED: '1'
      }
    }
  }

  // The backend source belongs to the checkout, not to the chosen workspace:
  // in development the workbench can open any folder while still running this
  // repository's server.
  const projectRoot = path.resolve(app.getAppPath(), '..')
  const sourceRoot = path.join(projectRoot, 'src')
  const devCache = path.join(projectRoot, 'packaging', 'dist', 'tiktoken-cache')
  return {
    command: pythonExecutable(projectRoot),
    args: ['-m', 'main', '--workspace', root, '--port', '0', '--token', token],
    cwd: sourceRoot,
    env: {
      ...process.env,
      PYTHONPATH: sourceRoot,
      PYTHONUNBUFFERED: '1',
      ...(existsSync(devCache) ? { TIKTOKEN_CACHE_DIR: devCache } : {})
    }
  }
}

function stopServer(): void {
  serverGeneration += 1
  if (server) {
    server.kill('SIGTERM')
    server = null
  }
  serverUrl = null
  starting = null
}

function startServer(root?: string): Promise<string> {
  if (!root && serverUrl) return Promise.resolve(serverUrl)
  if (!root && starting) return starting

  const generation = ++serverGeneration

  starting = (async () => {
    const resolved = await resolveWorkspace(root)
    if (generation !== serverGeneration) {
      throw new Error('The workspace changed while the bridge was starting.')
    }
    workspaceRoot = resolved

    const spec = backendCommand(resolved)
    const child = spawn(spec.command, spec.args, {
      cwd: spec.cwd,
      env: spec.env
    })
    server = child

    return await new Promise<string>((resolve, reject) => {
      let stdout = ''
      let stderr = ''
      let settled = false

      const finish = (error: Error | null, url?: string): void => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        if (error) reject(error)
        else if (url) resolve(url)
      }

      const timer = setTimeout(() => {
        if (settled) return
        child.kill()
        finish(new Error('The local bridge did not start within 25 seconds.'))
      }, 25_000)

      child.stdout.setEncoding('utf8')
      child.stdout.on('data', (chunk: string) => {
        stdout += chunk
        const match = stdout.match(/EVATEAM_SERVER_READY (\S+)/)
        if (match?.[1]) {
          serverUrl = match[1]
          finish(null, serverUrl)
        }
      })

      child.stderr.setEncoding('utf8')
      child.stderr.on('data', (chunk: string) => {
        stderr += chunk
        if (isDev) process.stderr.write(`[evateam-server] ${chunk}`)
      })

      child.on('error', (error) => {
        finish(new Error(`Could not start the local bridge: ${error.message}`))
      })

      child.on('exit', (code) => {
        if (generation !== serverGeneration) return
        server = null
        serverUrl = null
        starting = null
        if (!settled) {
          const reason = stderr.trim().split('\n').slice(-6).join('\n')
          finish(
            new Error(
              `The local bridge exited with code ${code ?? 'unknown'}.` +
                (reason ? `\n${reason}` : '')
            )
          )
        }
      })
    })
  })()

  starting.catch(() => {
    if (generation === serverGeneration) starting = null
  })
  return starting
}

//: Point the app at a workspace: restart the bridge on it, remember it, and
//: reload. Every part of the session state belongs to the old workspace -- its
//: logs, its file tree, its conversation -- so a reload is the honest reset
//: rather than a partial rewrite of the renderer.
async function openWorkspace(root: string): Promise<{ current: string | null; recent: WorkspaceView[] }> {
  if (!isDirectory(root)) {
    throw new Error(`Not a folder: ${root}`)
  }

  const previous = workspaceRoot || readIndex().current
  stopServer()
  workspaceRoot = ''

  try {
    await startServer(root)
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error)
    dialog.showErrorBox('EvaTeam could not open that workspace', message)
    // Put the old workspace back so a mistyped path does not leave the app
    // unable to answer anything.
    if (previous && previous !== root) {
      try {
        await startServer(previous)
      } catch {
        // The fallback failed too; the next launch will ask again.
      }
    }
    throw error
  }

  const index = rememberWorkspace(root)
  // Let the IPC reply land before navigating away from the current renderer.
  setTimeout(() => mainWindow?.webContents.reload(), 180)
  return indexView(index)
}

async function chooseWorkspace(): Promise<{ current: string | null; recent: WorkspaceView[] } | null> {
  const chosen = await pickWorkspace()
  if (!chosen) return null
  return openWorkspace(chosen)
}

// --------------------------------------------------------------------------- //
// Window
// --------------------------------------------------------------------------- //

function createWindow(): void {
  const icon = iconPath()
  const window = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1060,
    minHeight: 700,
    show: false,
    titleBarStyle: 'hiddenInset',
    trafficLightPosition: { x: 18, y: 18 },
    backgroundColor: '#e7e9e2',
    title: 'EvaTeam',
    icon: existsSync(icon) ? icon : undefined,
    webPreferences: {
      preload: path.join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })

  mainWindow = window

  window.on('ready-to-show', () => window.show())
  window.on('closed', () => {
    mainWindow = null
  })

  if (process.env.EVATEAM_CAPTURE) {
    window.webContents.once('did-finish-load', () => {
      setTimeout(() => {
        void window.webContents.capturePage().then((image) => {
          const target = process.env.EVATEAM_CAPTURE as string
          writeFileSync(target, image.toPNG())
          console.log(`captured ${target}`)
          app.quit()
        })
      }, 5000)
    })
  }

  window.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) void shell.openExternal(url)
    return { action: 'deny' }
  })

  if (isDev && process.env.ELECTRON_RENDERER_URL) {
    void window.loadURL(process.env.ELECTRON_RENDERER_URL)
  } else {
    void window.loadFile(path.join(__dirname, '../renderer/index.html'))
  }
}

// --------------------------------------------------------------------------- //
// IPC
// --------------------------------------------------------------------------- //

function isAllowedPath(target: string): boolean {
  const resolved = path.resolve(target)
  const config = path.join(os.homedir(), '.evateam', 'config.toml')
  return (
    resolved === config ||
    resolved.startsWith(path.join(workspaceRoot, path.sep)) ||
    resolved === workspaceRoot
  )
}

function registerIpc(): void {
  ipcMain.handle('eva:context', async () => {
    const url = await startServer()
    return {
      serverUrl: url,
      token,
      workspace: workspaceRoot,
      platform: process.platform,
      version: app.getVersion()
    }
  })

  ipcMain.handle('eva:choose-workspace', () => chooseWorkspace())

  ipcMain.handle('eva:workspaces', () => indexView(readIndex()))

  ipcMain.handle('eva:switch-workspace', async (_event, target: unknown) => {
    if (typeof target !== 'string' || !path.isAbsolute(target)) {
      throw new Error('A workspace must be an absolute path.')
    }
    return openWorkspace(path.resolve(target))
  })

  ipcMain.handle('eva:forget-workspace', (_event, target: unknown) => {
    if (typeof target !== 'string' || !path.isAbsolute(target)) {
      throw new Error('A workspace must be an absolute path.')
    }
    const resolved = path.resolve(target)
    if (resolved === workspaceRoot) {
      // Removing the open workspace would leave the list pointing at nothing
      // while the bridge keeps serving it. Switch first, then forget.
      throw new Error('Close this workspace before removing it from the list.')
    }
    return indexView(forgetWorkspace(resolved))
  })

  ipcMain.handle('eva:open-external', async (_event, url: unknown) => {
    if (typeof url !== 'string' || !/^https?:\/\//.test(url)) return false
    await shell.openExternal(url)
    return true
  })

  ipcMain.handle('eva:reveal', async (_event, target: unknown) => {
    if (typeof target !== 'string' || !isAllowedPath(target)) return false
    shell.showItemInFolder(path.resolve(target))
    return true
  })

  ipcMain.handle('eva:config-path', () => path.join(os.homedir(), '.evateam', 'config.toml'))

  ipcMain.handle('eva:open-config', async () => {
    const config = path.join(os.homedir(), '.evateam', 'config.toml')
    const error = await shell.openPath(config)
    return error === ''
  })
}

// --------------------------------------------------------------------------- //
// Lifecycle
// --------------------------------------------------------------------------- //

app.on('second-instance', () => {
  if (!mainWindow) return
  if (mainWindow.isMinimized()) mainWindow.restore()
  mainWindow.show()
  mainWindow.focus()
})

app.whenReady().then(() => {
  if (!hasInstanceLock) return
  const icon = iconPath()
  if (process.platform === 'darwin' && existsSync(icon)) {
    app.dock?.setIcon(icon)
  }
  registerIpc()
  createWindow()
  void startServer().catch((error) => {
    console.error('[evateam] bridge failed to start:', error)
  })

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow()
  })
})

app.on('before-quit', () => {
  stopServer()
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
