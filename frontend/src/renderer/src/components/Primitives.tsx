import { useState } from 'react'
import { Button } from 'glisse'
import { useT } from '../store'
import { Icon } from './Icons'

export function Kbd({ children }: { children: React.ReactNode }) {
  return <kbd className="kbd">{children}</kbd>
}

export function CopyButton({
  text,
  label,
  className
}: {
  text: string
  label?: string
  className?: string
}) {
  const t = useT()
  const title = label ?? t('common.copy')
  const [copied, setCopied] = useState(false)

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      const area = document.createElement('textarea')
      area.value = text
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      area.remove()
    }
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1400)
  }

  return (
    <Button
      variant="glass"
      size="sm"
      className={`copy-button ${className ?? ''}`}
      onClick={() => void copy()}
      icon={<Icon name={copied ? 'check' : 'copy'} />}
      aria-label={copied ? t('common.copied') : title}
      title={copied ? t('common.copied') : title}
    />
  )
}

export function StatusDot({
  tone = 'idle',
  pulse = false
}: {
  tone?: 'idle' | 'live' | 'error' | 'muted'
  pulse?: boolean
}) {
  return <span className={`status-dot status-dot-${tone} ${pulse ? 'is-pulsing' : ''}`} />
}
