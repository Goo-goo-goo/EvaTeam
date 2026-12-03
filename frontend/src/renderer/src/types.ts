export interface Usage {
  input_tokens: number
  output_tokens: number
  cache_read_tokens?: number
  cache_write_tokens?: number
  reasoning_tokens?: number
}

export interface WorkspaceSummary {
  name: string
  path: string
  branch: string | null
  is_git: boolean
  dirty: boolean
  changes: number
}

export interface ProviderSummary {
  name: string
  model: string
  models: string[]
  base_url: string | null
  max_input_tokens: number | null
  max_output_tokens: number | null
}

export interface SandboxSummary {
  mode: 'read-only' | 'workspace-write' | 'full-access' | string
  root: string
  bash: 'kernel' | 'process' | string
  files: 'guarded' | 'open' | string
}

export interface ToolsSummary {
  preset: string
  names: string[]
}

export interface SessionSummary {
  id: string
  title: string
  preview: string
  created_at: string
  updated_at: string
  status: 'running' | 'failed' | 'idle' | string
  messages: number
  archived: boolean
}

export interface Bootstrap {
  workspace: WorkspaceSummary
  provider: ProviderSummary
  tools: ToolsSummary
  sandbox: SandboxSummary
  sessions: SessionSummary[]
}

export interface Config {
  workspace: WorkspaceSummary
  provider: ProviderSummary
  tools: ToolsSummary
  sandbox: SandboxSummary
}

export interface ContextSummary {
  tokens: number
  budget: number | null
  ratio: number | null
  threshold: number
}

export interface SessionDetail {
  id: string
  title: string
  preview: string
  created_at: string
  updated_at: string
  status: 'running' | 'failed' | 'idle' | string
  messages: ApiMessage[]
  usage: Usage
  rounds: number
  context: ContextSummary
  running: boolean
  model: ModelRef | null
}

export interface TextBlock {
  type: 'text'
  text: string
}

export interface ToolCallBlock {
  type: 'tool_call'
  id: string
  name: string
  arguments: Record<string, unknown>
  raw_arguments?: string | null
}

export interface ToolResultBlock {
  type: 'tool_result'
  tool_call_id: string
  content: string
  is_error?: boolean
}

export interface ImageBlock {
  type: 'image'
  source: { kind: string; value: string; mime_type?: string | null }
}

export interface ThinkingBlock {
  type: 'thinking'
  text: string
}

export type MessageBlock =
  | TextBlock
  | ToolCallBlock
  | ToolResultBlock
  | ImageBlock
  | ThinkingBlock

export interface ApiMessage {
  id?: string | null
  role: 'user' | 'assistant' | 'tool' | 'system'
  content: MessageBlock[]
  created_at?: string | null
  stop_reason?: string | null
  usage?: Usage | null
  model?: string | null
}

export interface TreeNode {
  name: string
  path: string
  type: 'dir' | 'file'
  children?: TreeNode[]
  collapsed?: boolean
}

export interface ChangedFile {
  path: string
  status: string
  code: string
  additions: number
  deletions: number
}

export interface Changes {
  is_git: boolean
  branch: string | null
  files: ChangedFile[]
  additions: number
  deletions: number
}

export interface FilePreview {
  path: string
  content: string
  truncated: boolean
  bytes: number
  language: string
}

export interface DiffPreview {
  path: string
  patch: string
  truncated: boolean
}

// -- conversation items ---------------------------------------------------- //

export interface UserItem {
  kind: 'user'
  id: string
  text: string
  at?: number
  //: Data URLs for the thumbnails this turn carried.
  images?: string[]
}

export interface AssistantItem {
  kind: 'assistant'
  id: string
  text: string
  model?: string
  at?: number
  streaming?: boolean
}

export interface ToolItem {
  kind: 'tool'
  id: string
  callId: string
  name: string
  argsText: string
  args: Record<string, unknown> | null
  result?: string
  isError?: boolean
  status: 'running' | 'waiting' | 'done' | 'error'
  startedAt: number
  endedAt?: number
}

/**
 * The model's reasoning, kept apart from its answer.
 *
 * A separate item rather than a field on the assistant turn: it arrives before
 * the text, can span a tool call, and the UI folds it away by default.
 */
export interface ReasoningItem {
  kind: 'reasoning'
  id: string
  text: string
  streaming?: boolean
  at?: number
}

export interface ErrorItem {
  kind: 'error'
  id: string
  message: string
  code?: string
}

export interface NoticeItem {
  kind: 'notice'
  id: string
  text: string
}

export type ThreadItem =
  | UserItem
  | AssistantItem
  | ReasoningItem
  | ToolItem
  | ErrorItem
  | NoticeItem

export type TodoStatus = 'pending' | 'in_progress' | 'completed'

export interface Todo {
  content: string
  status: TodoStatus
}

export interface Thread {
  id: string
  title: string
  items: ThreadItem[]
  status: 'idle' | 'running' | 'failed' | 'stopped'
  startedAt?: number
  elapsedMs?: number
  contextTokens: number
  contextBudget: number | null
  usage: Usage
  rounds: number
  todos: Todo[]
  createdAt?: string
  updatedAt?: string
  draft?: boolean
}

export interface AgUiEvent {
  type: string
  [key: string]: unknown
}

export interface ModelOption {
  provider: string
  name: string
  max_input_tokens: number | null
  max_output_tokens: number | null
}

export interface ProviderRecord {
  name: string
  base_url: string | null
  default_model: string | null
  models: ModelOption[]
  //: Whether a key is stored. The value itself never leaves the server.
  has_key: boolean
  is_default: boolean
}

export interface ProviderList {
  providers: ProviderRecord[]
  model_options: ModelOption[]
}

export interface ModelRef {
  provider: string
  model: string
}

export interface ProviderModelInput {
  name: string
  max_input_tokens: number | null
  max_output_tokens: number | null
}

export interface ProviderInput {
  name: string
  base_url: string | null
  api_key: string | null
  default_model: string | null
  models: ProviderModelInput[]
  is_default: boolean
}

export interface UploadResponse {
  path: string
  mime_type: string
  bytes: number
}

export interface UploadRef {
  path: string
  mime_type: string
}

//: An image the user attached but has not sent yet. ``dataUrl`` is what the
//: composer previews; ``ref`` is what the run eventually references.
export interface PendingImage {
  id: string
  name: string
  dataUrl: string
  ref: UploadRef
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

export interface EvaRuntime {
  serverUrl: string
  token: string
  workspace: string
  platform: string
  version: string
}

export type RightTab = 'files' | 'changes' | 'context'

export type ViewerState =
  | { kind: 'diff'; path: string; loading: boolean; patch?: string; error?: string }
  | {
      kind: 'file'
      path: string
      loading: boolean
      content?: string
      language?: string
      truncated?: boolean
      error?: string
    }
