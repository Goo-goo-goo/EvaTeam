import { useEffect, useState } from 'react'
import clsx from 'clsx'
import { Progress } from 'glisse'
import { useActiveThread, useT } from '../store'
import type { Todo } from '../types'
import { Icon } from './Icons'

function Mark({ status }: { status: Todo['status'] }) {
  if (status === 'completed') {
    return (
      <span className="plan-mark is-done">
        <Icon name="check" size={9} strokeWidth={2} />
      </span>
    )
  }
  if (status === 'in_progress') {
    return (
      <span className="plan-mark is-active">
        <span />
      </span>
    )
  }
  return <span className="plan-mark" />
}

export function PlanStrip() {
  const t = useT()
  const thread = useActiveThread()
  const todos = thread?.todos ?? []
  const [open, setOpen] = useState(false)
  const activeKey = todos.map((todo) => todo.status).join('|')

  useEffect(() => {
    setOpen(false)
  }, [thread?.id])

  useEffect(() => {
    if (todos.some((todo) => todo.status === 'in_progress')) setOpen(true)
    // ``todos`` is a fresh array on every render; the status string is the
    // part that actually changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeKey, thread?.id])

  if (!todos.length) return null

  const done = todos.filter((todo) => todo.status === 'completed').length
  const active = todos.find((todo) => todo.status === 'in_progress')
  const next = todos.find((todo) => todo.status === 'pending')
  const current = active ?? next

  return (
    <div className="plan-wrap">
      <section className={clsx('plan', open && 'is-open')} aria-label={t('plan.title')}>
        <button
          type="button"
          className="plan-head"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
        >
          <span className="plan-title">{t('plan.title')}</span>
          <span className="plan-count mono">
            {done}/{todos.length}
          </span>
          <Progress
            className="plan-meter"
            value={done}
            max={todos.length}
            aria-label={t('plan.progress')}
          />
          {!open && current ? <span className="plan-current">{current.content}</span> : null}
          <span className="plan-chevron">
            <Icon name={open ? 'chevron-down' : 'chevron-right'} size={11} />
          </span>
        </button>
        {open ? (
          <ol className="plan-list">
            {todos.map((todo, index) => (
              <li key={`${todo.content}-${index}`} className={clsx('plan-item', `is-${todo.status}`)}>
                <Mark status={todo.status} />
                <span>{todo.content}</span>
                <span className="sr-only">
                  {todo.status === 'completed'
                    ? t('plan.completed')
                    : todo.status === 'in_progress'
                      ? t('plan.inProgress')
                      : t('plan.pending')}
                </span>
              </li>
            ))}
          </ol>
        ) : null}
      </section>
    </div>
  )
}
