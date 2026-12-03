import type { SVGProps } from 'react'

export type IconName =
  | 'plus'
  | 'search'
  | 'chevron-right'
  | 'chevron-down'
  | 'chevron-left'
  | 'settings'
  | 'sidebar'
  | 'panel'
  | 'send'
  | 'stop'
  | 'folder'
  | 'folder-open'
  | 'file'
  | 'branch'
  | 'lock'
  | 'terminal'
  | 'read'
  | 'edit'
  | 'write'
  | 'grep'
  | 'find'
  | 'list'
  | 'close'
  | 'copy'
  | 'check'
  | 'external'
  | 'alert'
  | 'clock'
  | 'refresh'
  | 'spark'
  | 'diff'
  | 'todo'
  | 'arrow-right'
  | 'arrow-up-right'
  | 'command'
  | 'more'

const PATHS: Record<IconName, React.ReactNode> = {
  plus: <path d="M8 3.2v9.6M3.2 8h9.6" />,
  search: (
    <>
      <circle cx="7.1" cy="7.1" r="4.1" />
      <path d="m10.2 10.2 2.9 2.9" />
    </>
  ),
  'chevron-right': <path d="m6.2 3.8 4.2 4.2-4.2 4.2" />,
  'chevron-down': <path d="m3.8 6.2 4.2 4.2 4.2-4.2" />,
  'chevron-left': <path d="M9.8 3.8 5.6 8l4.2 4.2" />,
  settings: (
    <>
      <path d="M2.2 4.6h4.1M9.5 4.6h4.3M2.2 11.4h4.1M9.5 11.4h4.3" />
      <circle cx="8" cy="4.6" r="1.6" />
      <circle cx="8" cy="11.4" r="1.6" />
    </>
  ),
  sidebar: (
    <>
      <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1" />
      <path d="M6.4 2.8v10.4" />
    </>
  ),
  panel: (
    <>
      <rect x="2.2" y="2.8" width="11.6" height="10.4" rx="1" />
      <path d="M9.8 2.8v10.4" />
    </>
  ),
  send: <path d="M8 12.8V3.4M3.9 7.5 8 3.4l4.1 4.1" />,
  stop: <rect x="4.6" y="4.6" width="6.8" height="6.8" rx="0.8" fill="currentColor" stroke="none" />,
  folder: <path d="M2.4 4.6c0-.6.5-1.1 1.1-1.1h2.5l1.2 1.4h5.3c.6 0 1.1.5 1.1 1.1v5.4c0 .6-.5 1.1-1.1 1.1H3.5c-.6 0-1.1-.5-1.1-1.1V4.6Z" />,
  'folder-open': (
    <>
      <path d="M2.4 5.2c0-.6.5-1.1 1.1-1.1h2.5l1.2 1.4h4.6c.6 0 1.1.5 1.1 1.1v.6" />
      <path d="M2.4 6.3h11.2l-1.3 5.1c-.1.4-.5.7-.9.7H3.6c-.4 0-.8-.3-.9-.7L2.4 6.3Z" />
    </>
  ),
  file: (
    <>
      <path d="M4 2.5h5.1l2.9 2.9v8.1H4V2.5Z" />
      <path d="M9.1 2.5v3h2.9" />
    </>
  ),
  branch: (
    <>
      <circle cx="4.6" cy="3.8" r="1.6" />
      <circle cx="4.6" cy="12.2" r="1.6" />
      <circle cx="11.4" cy="5.2" r="1.6" />
      <path d="M4.6 5.4v5.2M11.4 6.8c0 2.3-2.1 2.6-4.2 3.1" />
    </>
  ),
  lock: (
    <>
      <rect x="3.4" y="7" width="9.2" height="6.2" rx="1" />
      <path d="M5.4 7V5.2a2.6 2.6 0 0 1 5.2 0V7" />
    </>
  ),
  terminal: (
    <>
      <rect x="2.2" y="3.2" width="11.6" height="9.6" rx="1" />
      <path d="m5 6.2 2 1.8-2 1.8M8.8 10h2.4" />
    </>
  ),
  read: (
    <>
      <rect x="2.8" y="2.6" width="10.4" height="10.8" rx="1" />
      <path d="M5.4 5.6h5.2M5.4 8h5.2M5.4 10.4h3.2" />
    </>
  ),
  edit: (
    <>
      <path d="M10.6 2.8 13.2 5.4 6.5 12.1l-3.3.7.7-3.3 6.7-6.7Z" />
      <path d="m9.2 4.2 2.6 2.6" />
    </>
  ),
  write: (
    <>
      <path d="M4 2.6h4.6l2.7 2.7v3.1" />
      <path d="M4 2.6v10.8h4" />
      <path d="M8.6 2.6v2.7h2.7M10.7 9.4v4M8.7 11.4h4" />
    </>
  ),
  grep: (
    <>
      <circle cx="6.8" cy="6.8" r="3.8" />
      <path d="m9.7 9.7 3.4 3.4M5 5.6h3.6M5 7.4h2.4" />
    </>
  ),
  find: (
    <>
      <path d="M2.4 4.7c0-.5.4-.9.9-.9h2.2l1.1 1.2h4.2c.5 0 .9.4.9.9v2" />
      <path d="M2.4 5.9h9.9v2.3" />
      <circle cx="10.2" cy="10.2" r="2.5" />
      <path d="m12 12 1.7 1.7" />
    </>
  ),
  list: <path d="M5.6 4.2h7.6M5.6 8h7.6M5.6 11.8h7.6M3 4.2h.1M3 8h.1M3 11.8h.1" />,
  close: <path d="m4 4 8 8M12 4l-8 8" />,
  copy: (
    <>
      <rect x="5.2" y="5.2" width="7.6" height="8.2" rx="1" />
      <path d="M10.6 5.2V3.6c0-.6-.5-1-1-1H4.2c-.6 0-1 .4-1 1v7.1c0 .6.4 1 1 1h1.2" />
    </>
  ),
  check: <path d="m3.2 8.3 3 3 6.6-6.6" />,
  external: (
    <>
      <path d="M9.2 3.2h3.6v3.6M12.8 3.2 7.6 8.4" />
      <path d="M11.6 9.4v2.8c0 .4-.4.8-.8.8H3.6c-.4 0-.8-.4-.8-.8V4.8c0-.4.4-.8.8-.8h2.8" />
    </>
  ),
  alert: (
    <>
      <path d="M8 2.6 14 13H2L8 2.6Z" />
      <path d="M8 6.4v3M8 11.2h.1" />
    </>
  ),
  clock: (
    <>
      <circle cx="8" cy="8" r="5.6" />
      <path d="M8 4.8V8l2.1 1.3" />
    </>
  ),
  refresh: (
    <>
      <path d="M12.8 5.4A5.2 5.2 0 1 0 13 9.7" />
      <path d="M12.9 2.8v2.9H10" />
    </>
  ),
  spark: <path d="M8 2.2c.5 3.1 2.7 5.3 5.8 5.8-3.1.5-5.3 2.7-5.8 5.8-.5-3.1-2.7-5.3-5.8-5.8 3.1-.5 5.3-2.7 5.8-5.8Z" />,
  diff: (
    <>
      <path d="M3 4h3M4.5 2.5v3M3 11.8h3" />
      <path d="M9 4h4M9 11.8h4" />
    </>
  ),
  todo: (
    <>
      <rect x="2.6" y="3" width="2.4" height="2.4" rx="0.3" />
      <rect x="2.6" y="6.8" width="2.4" height="2.4" rx="0.3" />
      <rect x="2.6" y="10.6" width="2.4" height="2.4" rx="0.3" />
      <path d="M7 4.2h6.4M7 8h6.4M7 11.8h4.6" />
    </>
  ),
  'arrow-right': <path d="M3 8h9.2M9 4.8 12.2 8 9 11.2" />,
  'arrow-up-right': <path d="M4.4 11.6 11.6 4.4M5.8 4.4h5.8v5.8" />,
  command: <path d="M6 6h4v4H6zM6 6V4.7a1.7 1.7 0 1 0-1.7 1.7H6Zm4 0h1.3a1.7 1.7 0 1 0-1.7-1.7V6ZM6 10H4.7a1.7 1.7 0 1 0 1.7 1.7V10Zm4 0h1.3a1.7 1.7 0 1 1-1.7 1.7V10Z" />,
  more: <path d="M3.5 8h.1M8 8h.1M12.5 8h.1" />
}

interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName
  size?: number
  strokeWidth?: number
}

export function Icon({ name, size, strokeWidth = 1.45, ...props }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      {...props}
    >
      {PATHS[name]}
    </svg>
  )
}

const TOOL_ICONS: Record<string, IconName> = {
  read: 'read',
  write: 'write',
  edit: 'edit',
  bash: 'terminal',
  grep: 'grep',
  find: 'find',
  ls: 'list',
  todo: 'todo'
}

export function toolIcon(name: string): IconName {
  return TOOL_ICONS[name] ?? 'terminal'
}
