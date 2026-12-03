import { useCallback, useEffect, useRef, useState } from 'react'
import { Canvas } from './components/Canvas'
import { Chat } from './components/Chat'
import { DataDialog } from './components/DataDialog'
import { OrdersDialog } from './components/OrdersDialog'
import { Preview } from './components/Preview'
import { ProjectsDialog } from './components/ProjectsDialog'
import { PublishDialog } from './components/PublishDialog'
import { StatusBadge } from './components/StatusBadge'
import { ThemePicker } from './components/ThemePicker'
import { VersionHistory } from './components/VersionHistory'
import { useProjectSocket } from './hooks/useProjectSocket'
import { useI18n } from './lib/i18n'
import { shrinkImage } from './lib/images'
import { ApiError, api, claimPrivateLink, forgetProject, rememberedProject, rememberProject, storedProjects } from './lib/api'

type Panel = 'none' | 'themes' | 'history' | 'publish' | 'orders' | 'data' | 'projects'

async function logoDataUrl(file: File): Promise<string> {
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    throw new Error('Choose a PNG, JPEG, or WebP logo.')
  }
  if (file.size > 2_000_000) throw new Error('Choose a logo smaller than 2 MB.')
  const image = await createImageBitmap(file)
  const scale = Math.min(1, 512 / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(image.width * scale))
  canvas.height = Math.max(1, Math.round(image.height * scale))
  const context = canvas.getContext('2d')
  if (!context) {
    image.close()
    throw new Error('Could not prepare this image.')
  }
  context.drawImage(image, 0, 0, canvas.width, canvas.height)
  image.close()
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/webp', 0.82))
  if (!blob) throw new Error('Could not prepare this image.')
  if (blob.size > 256_000) throw new Error('This logo is too detailed. Choose a smaller image.')
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error ?? new Error('Could not read this image.'))
    reader.readAsDataURL(blob)
  })
}

async function openProject(): Promise<string> {
  const claimed = claimPrivateLink()
  const candidates = [claimed, rememberedProject(), ...storedProjects().map((item) => item.id)]
  for (const id of new Set(candidates.filter((item): item is string => Boolean(item)))) {
    try {
      await api.getProject(id)
      rememberProject(id)
      return id
    } catch (error) {
      if (!(error instanceof ApiError) || (error.status !== 404 && error.status !== 403)) throw error
      forgetProject(id)
    }
  }
  const created = await api.createProject()
  rememberProject(created.id, created.owner_token)
  return created.id
}

export default function App() {
  const [projectId, setProjectId] = useState<string | null>(null)
  const [bootError, setBootError] = useState<string | null>(null)
  const [panel, setPanel] = useState<Panel>('none')
  const [viewport, setViewport] = useState<'desktop' | 'mobile'>('desktop')
  const [toast, setToast] = useState<string | null>(null)
  const [draftAddition, setDraftAddition] = useState<{ text: string; id: number } | null>(null)
  const projectInitialization = useRef<Promise<string> | null>(null)
  const logoInput = useRef<HTMLInputElement>(null)
  const photoInput = useRef<HTMLInputElement>(null)
  const socket = useProjectSocket(projectId)
  const { t, lang, toggleLang } = useI18n()
  const [unreadOrders, setUnreadOrders] = useState(0)

  useEffect(() => {
    projectInitialization.current ??= openProject()
    projectInitialization.current.then(setProjectId).catch((e) => setBootError(e.message))
  }, [])

  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(null), 3500)
    return () => window.clearTimeout(t)
  }, [toast])

  const notify = useCallback((msg: string) => setToast(t(msg)), [t])

  useEffect(() => {
    const onHashChange = () => {
      const claimed = claimPrivateLink()
      if (claimed) {
        setPanel('none')
        setProjectId(claimed)
      }
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    if (!projectId) return
    let active = true
    api.orderSummary(projectId).then((summary) => {
      if (active) setUnreadOrders(summary.new)
    }).catch(() => undefined)
    return () => {
      active = false
    }
  }, [projectId, socket.ordersTick])

  const announcedOrders = useRef(0)
  useEffect(() => {
    if (socket.newOrdersTick > announcedOrders.current) notify('New order received.')
    announcedOrders.current = socket.newOrdersTick
  }, [socket.newOrdersTick, notify])

  useEffect(() => {
    if (socket.freeLimitNotice) {
      setToast(t('The free AI limit for today is used up, so the assistant is using the low-cost model until {time}.', { time: socket.freeLimitNotice.until }))
    }
  }, [socket.freeLimitNotice, t])

  useEffect(() => {
    document.title = unreadOrders > 0 ? `(${unreadOrders}) Sketch2Site` : 'Sketch2Site'
  }, [unreadOrders])

  useEffect(() => {
    const onToast = (event: Event) => notify((event as CustomEvent<string>).detail)
    window.addEventListener('sketch2site:toast', onToast)
    return () => window.removeEventListener('sketch2site:toast', onToast)
  }, [notify])

  const newProject = async () => {
    try {
      const p = await api.createProject()
      rememberProject(p.id, p.owner_token)
      setPanel('none')
      setProjectId(p.id)
    } catch (e) {
      notify((e as Error).message)
    }
  }

  const switchProject = (id: string) => {
    rememberProject(id)
    setPanel('none')
    setProjectId(id)
  }

  const afterDelete = (id: string) => {
    if (id !== projectId) return
    setPanel('none')
    projectInitialization.current = openProject()
    projectInitialization.current.then(setProjectId).catch((e) => setBootError(e.message))
  }

  const undo = async () => {
    if (!projectId) return
    try {
      const v = await api.undo(projectId)
      notify(t('Back to v{number}: {label}', { number: v.number, label: v.label }))
    } catch (e) {
      notify((e as Error).message)
    }
  }

  const approve = async () => {
    if (!projectId) return
    try {
      const v = await api.approve(projectId)
      notify(t('Approved as v{number}. Ready to publish.', { number: v.number }))
    } catch (e) {
      notify((e as Error).message)
    }
  }

  const uploadLogo = async (file: File) => {
    try {
      const image = await logoDataUrl(file)
      if (!socket.send({ type: 'brand.logo', image })) {
        throw new Error('Not connected to the backend. Reconnect and try again.')
      }
    } catch (e) {
      notify((e as Error).message)
    }
  }

  const attachImage = async (file: File) => {
    if (!projectId) throw new Error('Not connected to the backend. Reconnect and try again.')
    return (await api.uploadImage(projectId, await shrinkImage(file))).url
  }

  const uploadPhoto = async (file: File) => {
    if (!projectId) return
    try {
      const { url } = await api.uploadImage(projectId, await shrinkImage(file))
      if (socket.sendChat(t('Add this photo to the page'), [url])) {
        notify('Adding the photo to the page...')
      } else {
        setDraftAddition({ text: `Add this photo to the page: ${url}`, id: Date.now() })
        notify('Photo uploaded. Say where it should go, then send.')
      }
    } catch (e) {
      notify((e as Error).message)
    }
  }

  if (bootError) {
    return (
      <div className="flex h-full items-center justify-center p-8 text-center">
        <div>
          <h1 className="text-xl font-semibold">{t('Cannot reach the backend')}</h1>
          <p className="mt-2 text-sm text-stone-500">
            {t('Start it with')} <code className="font-mono">uvicorn app.main:app --reload --port 8000</code>{' '}
            {t('in the backend folder, then reload this page.')}
          </p>
          <p className="mt-2 font-mono text-xs text-red-600">{bootError}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col">
      <header className="relative z-[500] flex h-12 shrink-0 items-center gap-3 border-b border-line bg-white px-3">
        <div className="flex items-center gap-2">
          <svg viewBox="0 0 32 32" className="h-6 w-6" aria-hidden>
            <rect width="32" height="32" rx="7" fill="#18181b" />
            <path d="M8 21c3-8 6 2 9-5s5 1 7-3" stroke="#fff" strokeWidth="2.5" fill="none" strokeLinecap="round" />
          </svg>
          <span className="hidden font-semibold tracking-tight sm:inline">Sketch2Site</span>
        </div>
        <StatusBadge conn={socket.conn} aiState={socket.aiState} aiMessage={socket.aiMessage} instantMs={socket.instantMs} />
        <div className="ms-auto flex min-w-0 items-center gap-2 overflow-x-auto whitespace-nowrap [&>*]:shrink-0">
          <button className="btn" onClick={toggleLang}>{lang === 'ar' ? 'English' : 'العربية'}</button>
          <button className="btn" onClick={() => logoInput.current?.click()} disabled={!projectId}>
            {t('Add logo')}
          </button>
          <input
            ref={logoInput}
            className="hidden"
            type="file"
            accept="image/png,image/jpeg,image/webp"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) void uploadLogo(file)
              event.target.value = ''
            }}
          />
          <button className="btn" onClick={() => photoInput.current?.click()} disabled={!projectId || !socket.editing}>
            {t('Add photo')}
          </button>
          <input
            ref={photoInput}
            className="hidden"
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) void uploadPhoto(file)
              event.target.value = ''
            }}
          />
          <button className="btn" onClick={() => setPanel(panel === 'projects' ? 'none' : 'projects')}>{t('Sites')}</button>
          <button className="btn" onClick={undo} disabled={!projectId} title={t('Go back to the previous saved version')}>{t('Undo change')}</button>
          <button className="btn" onClick={() => setPanel(panel === 'history' ? 'none' : 'history')}>{t('History')}</button>
          <button className="btn" onClick={() => setPanel(panel === 'orders' ? 'none' : 'orders')} disabled={!projectId}>
            {t('Orders')}
            {unreadOrders > 0 && (
              <span className="ms-1.5 rounded-full bg-red-600 px-1.5 text-xs font-semibold text-white">{unreadOrders}</span>
            )}
          </button>
          <button className="btn" onClick={() => setPanel(panel === 'data' ? 'none' : 'data')} disabled={!projectId}>{t('Data')}</button>
          <button className="btn" onClick={() => setPanel(panel === 'themes' ? 'none' : 'themes')}>{t('Styles')}</button>
          <button className="btn" onClick={approve} disabled={!projectId}>{t('Approve')}</button>
          <button className="btn btn-primary" onClick={() => setPanel('publish')} disabled={!projectId}>
            {socket.published ? t('Published') : t('Publish')}
          </button>
        </div>
        {panel === 'themes' && projectId && (
          <ThemePicker projectId={projectId} onClose={() => setPanel('none')} onError={notify} />
        )}
      </header>

      {!socket.editing && (
        <div role="status" className="flex shrink-0 flex-wrap items-center justify-center gap-3 bg-amber-100 px-3 py-2 text-sm text-amber-950">
          {t('This site is open in another tab, so this one is view only.')}
          <button className="btn" onClick={socket.claimEditing}>{t('Edit here instead')}</button>
        </div>
      )}

      <main className="grid min-h-0 flex-1 grid-cols-1 grid-rows-2 lg:grid-cols-2 lg:grid-rows-1">
      <section className="flex min-h-0 flex-col border-e border-line">
        <div className="flex h-9 shrink-0 items-center border-b border-line bg-white px-3">
          <span className="panel-label">{t('Your sketch')}</span>
        </div>
        <div dir="ltr" className="relative isolate min-h-0 flex-1">
          {!socket.editing && <div className="absolute inset-0 z-[400] cursor-not-allowed bg-white/40" aria-hidden />}
          {projectId && (
            <Canvas
              key={projectId}
              conn={socket.conn}
              send={socket.send}
              setHandlers={socket.setCanvasHandlers}
              licenseKey={import.meta.env.VITE_TLDRAW_LICENSE_KEY}
            />
          )}
        </div>
      </section>
      <section className="relative flex min-h-0 flex-col">
        <div className="flex h-9 shrink-0 items-center justify-between border-b border-line bg-white px-3">
          <span className="panel-label">
            {t('Your website')}{' '}
            {socket.aiState === 'thinking' && (
              <span className="normal-case tracking-normal text-signal">{t('- building...')}</span>
            )}
          </span>
          <div className="flex overflow-hidden rounded-md border border-line text-xs">
            {(['desktop', 'mobile'] as const).map((v) => (
              <button
                key={v}
                onClick={() => setViewport(v)}
                className={'px-2 py-1 capitalize ' + (viewport === v ? 'bg-ink text-white' : 'bg-white')}
              >
                {t(v === 'desktop' ? 'desktop' : 'mobile')}
              </button>
            ))}
          </div>
        </div>
        {socket.pages.length > 1 && (
          <nav aria-label={t('Pages')} className="flex shrink-0 gap-1 overflow-x-auto border-b border-line bg-white px-3 py-1.5 text-xs">
            {socket.pages.map((p) => (
              <button
                key={p.slug || 'home'}
                onClick={() => socket.showPage(p.slug)}
                aria-current={socket.page === p.slug ? 'page' : undefined}
                className={'whitespace-nowrap rounded-md px-2 py-1 ' + (socket.page === p.slug ? 'bg-ink text-white' : 'hover:bg-stone-100')}
              >
                {p.name}
              </button>
            ))}
          </nav>
        )}
        <div className="relative min-h-0 flex-1">
          {projectId && <Preview key={projectId} html={socket.html} viewport={viewport} building={socket.aiState === 'thinking'} onNavigate={socket.showPage} />}
          {panel === 'history' && projectId && (
            <VersionHistory projectId={projectId} tick={socket.versionsTick} onClose={() => setPanel('none')} onError={notify} />
          )}
        </div>
      </section>
      </main>

      <footer className="h-44 shrink-0 lg:h-56 border-t border-line bg-stone-50">
        <Chat messages={socket.messages} draftReply={socket.draftReply} aiState={socket.aiState} aiAvailable={socket.aiAvailable} onSend={socket.sendChat} readOnly={!socket.editing} draftAddition={draftAddition} onAttach={attachImage} />
      </footer>

      {panel === 'publish' && projectId && (
        <PublishDialog
          projectId={projectId}
          published={socket.published}
          siteSuffix={socket.siteSuffix}
          onPublished={(site) => {
            socket.setPublished(site)
            if (site) notify(t('Live at {url}', { url: site.url }))
          }}
          onClose={() => setPanel('none')}
        />
      )}
      {panel === 'projects' && (
        <ProjectsDialog
          currentId={projectId}
          onOpen={switchProject}
          onCreate={newProject}
          onDeleted={afterDelete}
          onNotify={notify}
          onClose={() => setPanel('none')}
        />
      )}
      {panel === 'data' && projectId && (
        <DataDialog projectId={projectId} tick={socket.tablesTick} onClose={() => setPanel('none')} />
      )}
      {panel === 'orders' && projectId && (
        <OrdersDialog projectId={projectId} tick={socket.ordersTick} onClose={() => setPanel('none')} />
      )}

      {toast && (
        <div className="fixed bottom-60 left-1/2 z-[800] -translate-x-1/2 rounded-md bg-ink px-4 py-2 text-sm text-white shadow-lg">
          {toast}
        </div>
      )}
    </div>
  )
}
