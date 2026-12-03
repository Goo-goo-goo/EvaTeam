import { useEffect, useRef, useState } from 'react'
import clsx from 'clsx'
import { Button, Glass } from 'glisse'
import { useActiveThread, useApp, useT } from '../store'
import { ApiClient } from '../lib/api'
import { cjkLang } from '../lib/format'
import type { PendingImage } from '../types'
import { Icon } from './Icons'
import { ModelPicker } from './ModelPicker'

export function Composer() {
  const t = useT()
  const [value, setValue] = useState('')
  const textarea = useRef<HTMLTextAreaElement>(null)
  const thread = useActiveThread()
  const config = useApp((state) => state.config)
  const send = useApp((state) => state.send)
  const stop = useApp((state) => state.stop)
  const setSettings = useApp((state) => state.setSettings)
  const seed = useApp((state) => state.composerSeed)
  const demo = useApp((state) => state.demo)

  const runtime = useApp((state) => state.runtime)
  const [images, setImages] = useState<PendingImage[]>([])
  const [uploading, setUploading] = useState(false)
  const [attachError, setAttachError] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  const running = thread?.status === 'running'
  const sandbox = config?.sandbox.mode ?? 'workspace-write'

  useEffect(() => {
    const element = textarea.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, 168)}px`
  }, [value])

  useEffect(() => {
    if (!seed.nonce) return
    setValue(seed.text)
    const element = textarea.current
    if (element) {
      element.focus()
      const end = seed.text.length
      element.setSelectionRange(end, end)
    }
  }, [seed])

  async function attach(files: FileList | File[]) {
    const list = [...files].filter((file) => file.type.startsWith('image/'))
    if (list.length === 0) return
    if (!runtime) {
      setAttachError(t('composer.needDesktop'))
      return
    }
    setUploading(true)
    setAttachError(null)
    try {
      const uploaded = await Promise.all(
        list.map(async (file) => {
          const response = await new ApiClient(runtime).uploadImage(file)
          const dataUrl = await new Promise<string>((resolve) => {
            const reader = new FileReader()
            reader.onload = () => resolve(String(reader.result ?? ''))
            reader.readAsDataURL(file)
          })
          return {
            id: `${Date.now()}-${file.name}-${Math.random().toString(36).slice(2, 7)}`,
            name: file.name,
            dataUrl,
            ref: { path: response.path, mime_type: response.mime_type }
          } satisfies PendingImage
        })
      )
      setImages((current) => [...current, ...uploaded].slice(0, 12))
    } catch (error) {
      setAttachError(error instanceof Error ? error.message : String(error))
    } finally {
      setUploading(false)
    }
  }

  function submit() {
    if (running) return
    const text = value.trim()
    if (!text && images.length === 0) return
    setValue('')
    const payload = images.map((image) => ({ ref: image.ref, preview: image.dataUrl }))
    setImages([])
    void send(text, payload)
  }

  return (
    <div
      className={clsx('composer-wrap', dragging && 'is-dragging')}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes('Files')) return
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(event) => {
        if (!event.dataTransfer.files.length) return
        event.preventDefault()
        setDragging(false)
        void attach(event.dataTransfer.files)
      }}
    >
      {images.length > 0 ? (
        <div className="attach-strip">
          {images.map((image) => (
            <div className="attach-item" key={image.id}>
              <img src={image.dataUrl} alt={image.name} />
              <button
                type="button"
                className="attach-remove"
                onClick={() =>
                  setImages((current) => current.filter((item) => item.id !== image.id))
                }
                title={t('composer.removeImageTitle')}
                aria-label={t('composer.removeImage', { name: image.name })}
              >
                <Icon name="close" size={9} />
              </button>
            </div>
          ))}
          {uploading ? <span className="attach-note">{t('composer.uploading')}</span> : null}
        </div>
      ) : null}

      {attachError ? <p className="attach-error">{attachError}</p> : null}

      <Glass variant="regular" className={clsx('composer', running && 'is-running')}>
        <textarea
          ref={textarea}
          className="composer-input"
          value={value}
          lang={cjkLang(value)}
          rows={1}
          spellCheck={false}
          placeholder={
            demo
              ? t('composer.placeholderDemo')
              : running
                ? t('composer.placeholderRunning')
                : t('composer.placeholder')
          }
          aria-label={t('composer.label')}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              submit()
            }
          }}
          onPaste={(event) => {
            const files = [...event.clipboardData.files].filter((file) =>
              file.type.startsWith('image/')
            )
            if (files.length === 0) return
            event.preventDefault()
            void attach(files)
          }}
        />
        <div className="composer-foot">
          <div className="composer-chips">
            <Button
              variant="glass"
              size="sm"
              className="chip chip-attach"
              onClick={() => fileInput.current?.click()}
              disabled={uploading}
              icon={<Icon name="plus" />}
              aria-label={t('composer.attach')}
              title={t('composer.attach')}
            />
            <input
              ref={fileInput}
              type="file"
              accept="image/png,image/jpeg,image/gif,image/webp"
              multiple
              hidden
              onChange={(event) => {
                if (event.target.files) void attach(event.target.files)
                event.target.value = ''
              }}
            />
            <Button
              variant="glass"
              size="sm"
              className="chip"
              onClick={() => setSettings(true)}
              icon={<Icon name="lock" />}
              title={t('composer.sandboxTitle')}
            >
              <span>{sandbox}</span>
            </Button>
            <ModelPicker />
          </div>
          <div className="composer-actions">
            <span className="composer-hint">{t('composer.hint')}</span>
            {running ? (
              <Button
                variant="glass"
                size="sm"
                className="stop-button"
                onClick={stop}
                icon={<Icon name="stop" />}
              >
                {t('composer.stop')}
              </Button>
            ) : (
              <Button
                variant="filled"
                size="sm"
                className="send-button"
                onClick={submit}
                disabled={(!value.trim() && images.length === 0) || uploading}
                icon={<Icon name="send" />}
                aria-label={t('composer.send')}
                title={t('composer.send')}
              />
            )}
          </div>
        </div>
      </Glass>
      <p className="composer-disclaimer">{t('composer.disclaimer')}</p>
    </div>
  )
}
