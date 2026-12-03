import { useState } from 'react'
import { Button, Checkbox, Input } from 'glisse'
import { useApp, useT } from '../store'
import { Icon } from './Icons'
import type { ProviderInput, ProviderModelInput, ProviderRecord } from '../types'

interface ModelRow {
  name: string
  input: string
  output: string
}

interface Draft {
  name: string
  base_url: string
  api_key: string
  models: ModelRow[]
  default_model: string
  is_default: boolean
}

const BLANK_ROW: ModelRow = { name: '', input: '128000', output: '8192' }

const EMPTY: Draft = {
  name: '',
  base_url: '',
  api_key: '',
  models: [{ ...BLANK_ROW }],
  default_model: '',
  is_default: false
}

function draftOf(provider: ProviderRecord): Draft {
  return {
    name: provider.name,
    base_url: provider.base_url ?? '',
    api_key: '',
    models: provider.models.map((model) => ({
      name: model.name,
      input: model.max_input_tokens === null ? '' : String(model.max_input_tokens),
      output: model.max_output_tokens === null ? '' : String(model.max_output_tokens)
    })),
    default_model: provider.default_model ?? '',
    is_default: provider.is_default
  }
}

/** An empty field means "no limit", which the server stores as null. */
function limitOf(value: string): number | null {
  const trimmed = value.trim()
  if (!trimmed) return null
  const parsed = Number(trimmed)
  return Number.isFinite(parsed) && parsed >= 0 ? Math.floor(parsed) : null
}

/**
 * Add or edit one provider.
 *
 * A blank key means "keep the stored one" -- the value is never shown, so an
 * empty field cannot mean "clear".
 */
export function ProviderEditor({
  initial,
  onDone
}: {
  initial?: ProviderRecord
  onDone: () => void
}) {
  const [draft, setDraft] = useState<Draft>(initial ? draftOf(initial) : EMPTY)
  const t = useT()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const saveProvider = useApp((state) => state.saveProvider)
  const saveModel = useApp((state) => state.saveModel)

  function field<K extends keyof Draft>(key: K, value: Draft[K]): void {
    setDraft((current) => ({ ...current, [key]: value }))
  }

  function editRow(index: number, patch: Partial<ModelRow>): void {
    setDraft((current) => ({
      ...current,
      models: current.models.map((row, at) => (at === index ? { ...row, ...patch } : row))
    }))
  }

  function addRow(): void {
    setDraft((current) => ({ ...current, models: [...current.models, { ...BLANK_ROW }] }))
  }

  function removeRow(index: number): void {
    setDraft((current) => ({
      ...current,
      models: current.models.filter((_, at) => at !== index)
    }))
  }

  async function save(): Promise<void> {
    const name = draft.name.trim()
    const models: ProviderModelInput[] = draft.models
      .map((row) => ({
        name: row.name.trim(),
        max_input_tokens: limitOf(row.input),
        max_output_tokens: limitOf(row.output)
      }))
      .filter((row) => row.name.length > 0)

    if (!name || models.length === 0) {
      setError(t('provider.needsModel'))
      return
    }

    // Guarded above: a save without a model never reaches here.
    const primary = models[0]!
    const body: ProviderInput = {
      name,
      base_url: draft.base_url.trim() || null,
      api_key: draft.api_key.trim() || null,
      default_model: draft.default_model.trim() || null,
      models,
      is_default: draft.is_default
    }

    setBusy(true)
    setError(null)
    try {
      await saveProvider(body)
      if (draft.is_default) {
        const target = useApp
          .getState()
          .providers?.model_options.find(
            (option) =>
              option.provider === name &&
              option.name === (draft.default_model.trim() || primary.name)
          )
        if (target) await saveModel({ provider: target.provider, model: target.name })
      }
      onDone()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="provider-editor">
      <div className="provider-field">
        <label htmlFor="provider-name">{t('provider.name')}</label>
        <Input
          id="provider-name"
          size="sm"
          value={draft.name}
          onValueChange={(value) => field('name', value)}
          placeholder="deepseek"
        />
      </div>

      <div className="provider-field">
        <label htmlFor="provider-url">{t('provider.baseUrl')}</label>
        <Input
          id="provider-url"
          size="sm"
          value={draft.base_url}
          onValueChange={(value) => field('base_url', value)}
          placeholder="https://api.deepseek.com/v1"
        />
      </div>

      <div className="provider-field">
        <label htmlFor="provider-key">
          {t('provider.apiKey')}
          {initial?.has_key ? (
            <span className="provider-hint">{t('provider.keyStored')}</span>
          ) : null}
        </label>
        <Input
          id="provider-key"
          size="sm"
          type="password"
          value={draft.api_key}
          onValueChange={(value) => field('api_key', value)}
          placeholder={initial?.has_key ? '••••••••' : 'sk-…'}
        />
      </div>

      <div className="provider-field">
        <label>
          {t('provider.models')}
          <span className="provider-hint">{t('provider.noCap')}</span>
        </label>
        <div className="model-editor">
          <div className="model-editor-head">
            <span>{t('provider.modelName')}</span>
            <span>{t('provider.context')}</span>
            <span>{t('provider.maxOut')}</span>
            <span />
          </div>
          {draft.models.map((row, index) => (
            <div className="model-editor-row" key={index}>
              <Input
                size="sm"
                aria-label={t('provider.modelNameLabel', { n: index + 1 })}
                value={row.name}
                onValueChange={(value) => editRow(index, { name: value })}
                placeholder="deepseek-chat"
              />
              <Input
                size="sm"
                aria-label={t('provider.modelContextLabel', { n: index + 1 })}
                value={row.input}
                onValueChange={(value) => editRow(index, { input: value })}
                placeholder="128000"
              />
              <Input
                size="sm"
                aria-label={t('provider.modelOutputLabel', { n: index + 1 })}
                value={row.output}
                onValueChange={(value) => editRow(index, { output: value })}
                placeholder="8192"
              />
              <Button
                variant="glass"
                size="sm"
                className="model-editor-remove"
                onClick={() => removeRow(index)}
                title={t('provider.removeModel')}
                aria-label={t('provider.removeModel')}
                disabled={draft.models.length === 1}
                icon={<Icon name="close" />}
              />
            </div>
          ))}
          <Button
            variant="glass"
            size="sm"
            className="model-editor-add"
            icon={<Icon name="plus" />}
            onClick={addRow}
          >
            {t('provider.addModel')}
          </Button>
        </div>
      </div>

      <div className="provider-field">
        <label htmlFor="provider-default">{t('provider.defaultModel')}</label>
        <Input
          id="provider-default"
          size="sm"
          value={draft.default_model}
          onValueChange={(value) => field('default_model', value)}
          placeholder={t('provider.firstModel')}
        />
      </div>

      <label className="provider-check">
        <Checkbox
          checked={draft.is_default}
          onCheckedChange={(checked) => field('is_default', checked)}
        />
        <span>{t('provider.useDefault')}</span>
      </label>

      {error ? <p className="provider-error">{error}</p> : null}

      <div className="provider-actions">
        <Button variant="glass" size="sm" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button variant="filled" size="sm" loading={busy} onClick={() => void save()}>
          {busy ? t('provider.saving') : t('provider.save')}
        </Button>
      </div>
    </div>
  )
}
