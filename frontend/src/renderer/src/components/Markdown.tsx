import { Children, isValidElement, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { cjkLang } from '../lib/format'
import { useT } from '../store'
import { CopyButton } from './Primitives'

function flatten(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(flatten).join('')
  if (isValidElement<{ children?: ReactNode }>(node)) return flatten(node.props.children)
  return ''
}

function languageOf(node: ReactNode): string {
  const child = Children.toArray(node)[0]
  if (isValidElement<{ className?: string }>(child)) {
    const match = /language-([\w-]+)/.exec(child.props.className ?? '')
    return match?.[1] ?? ''
  }
  return ''
}

export function Markdown({ children }: { children: string }) {
  const t = useT()
  return (
    <div className="prose" lang={cjkLang(children)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          a: ({ href, children: linkChildren }) => (
            <a href={href} target="_blank" rel="noreferrer" className="prose-link">
              {linkChildren}
            </a>
          ),
          pre: ({ children: codeChildren }) => {
            const language = languageOf(codeChildren)
            const text = flatten(codeChildren)
            return (
              <div className="code-block">
                <div className="code-block-head">
                  <span className="code-language">{language || 'text'}</span>
                  <CopyButton text={text} label={t('common.copyCode')} />
                </div>
                <pre>{codeChildren}</pre>
              </div>
            )
          },
          table: ({ children: tableChildren }) => (
            <div className="table-wrap">
              <table>{tableChildren}</table>
            </div>
          )
        }}
      >
        {children}
      </ReactMarkdown>
    </div>
  )
}
