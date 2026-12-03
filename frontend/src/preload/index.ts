import { contextBridge, ipcRenderer } from 'electron'

export interface EvaContext {
  serverUrl: string
  token: string
  workspace: string
  platform: NodeJS.Platform
  version: string
}

export interface WorkspaceEntry {
  path: string
  name: string
  openedAt: string
  //: False when the folder is gone or its volume is unmounted.
  available: boolean
}

export interface WorkspaceList {
  current: string | null
  recent: WorkspaceEntry[]
}

const api = {
  context: (): Promise<EvaContext> => ipcRenderer.invoke('eva:context'),
  chooseWorkspace: (): Promise<WorkspaceList | null> =>
    ipcRenderer.invoke('eva:choose-workspace'),
  workspaces: (): Promise<WorkspaceList> => ipcRenderer.invoke('eva:workspaces'),
  switchWorkspace: (path: string): Promise<WorkspaceList> =>
    ipcRenderer.invoke('eva:switch-workspace', path),
  forgetWorkspace: (path: string): Promise<WorkspaceList> =>
    ipcRenderer.invoke('eva:forget-workspace', path),
  openExternal: (url: string): Promise<boolean> =>
    ipcRenderer.invoke('eva:open-external', url),
  reveal: (path: string): Promise<boolean> => ipcRenderer.invoke('eva:reveal', path),
  configPath: (): Promise<string> => ipcRenderer.invoke('eva:config-path'),
  openConfig: (): Promise<boolean> => ipcRenderer.invoke('eva:open-config')
}

contextBridge.exposeInMainWorld('eva', api)

export type EvaApi = typeof api
