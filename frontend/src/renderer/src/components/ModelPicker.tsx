import { Select } from 'glisse'
import { useApp } from '../store'
import type { ModelOption } from '../types'

/** Model choice is written to the active session log by the store. */
export function ModelPicker() {
  const providers = useApp((state) => state.providers)
  const current = useApp((state) => state.currentModel)
  const saveModel = useApp((state) => state.saveModel)

  const options = providers?.model_options ?? []
  if (options.length === 0) return null

  const first = options[0] as ModelOption
  const active = current ?? { provider: first.provider, model: first.name }
  const activeIndex = Math.max(
    0,
    options.findIndex(
      (option) => option.provider === active.provider && option.name === active.model
    )
  )

  return (
    <Select
      aria-label="Model"
      className="model-picker"
      size="sm"
      value={String(activeIndex)}
      onValueChange={(value) => {
        const option = options[Number(value)]
        if (option) void saveModel({ provider: option.provider, model: option.name })
      }}
      items={options.map((option, index) => ({
        value: String(index),
        label: `${option.provider} / ${option.name}`
      }))}
    />
  )
}
