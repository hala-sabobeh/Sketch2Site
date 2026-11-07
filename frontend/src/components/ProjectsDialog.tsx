import { useEffect, useState } from 'react'
import { api, forgetProject, privateLink } from '../lib/api'
import { useI18n } from '../lib/i18n'
import type { ProjectSummary } from '../types'

interface Props {
  currentId: string | null
  onOpen: (id: string) => void
  onCreate: () => void
  onDeleted: (id: string) => void
  onNotify: (message: string) => void
  onClose: () => void
}

export function ProjectsDialog({ currentId, onOpen, onCreate, onDeleted, onNotify, onClose }: Props) {
  const { t } = useI18n()
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.summaries().then(setProjects).catch((e: unknown) => setError((e as Error).message))
  }, [])

  const rename = async (project: ProjectSummary, name: string) => {
    const trimmed = name.trim()
    if (!trimmed || trimmed === project.name) return
    try {
      await api.renameProject(project.id, trimmed)
      setProjects((rows) => rows?.map((row) => (row.id === project.id ? { ...row, name: trimmed } : row)) ?? null)
    } catch (e) {
      onNotify((e as Error).message)
    }
  }

  const copyLink = async (project: ProjectSummary) => {
    try {
      await navigator.clipboard.writeText(privateLink(project.id))
      onNotify(t('Private link copied. Anyone who has it can edit this site, so keep it safe.'))
    } catch {
      onNotify(t('Could not copy the link in this browser.'))
    }
  }

  const remove = async (project: ProjectSummary) => {
    if (!window.confirm(t('Delete "{name}" with its versions and orders? This cannot be undone.', { name: project.name }))) return
    try {
      await api.deleteProject(project.id)
      forgetProject(project.id)
      setProjects((rows) => rows?.filter((row) => row.id !== project.id) ?? null)
      onDeleted(project.id)
    } catch (e) {
      onNotify((e as Error).message)
    }
  }

  return (
    <div className="fixed inset-0 z-[700] flex items-center justify-center bg-black/30 p-4" onClick={onClose}>
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="projects-title"
        className="max-h-[80vh] w-full max-w-2xl overflow-hidden rounded-xl bg-white shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <header className="flex items-start justify-between gap-3 border-b border-line p-5">
          <div>
            <h2 id="projects-title" className="text-lg font-semibold">{t('Your sites')}</h2>
            <p className="mt-1 text-sm text-stone-500">
              {t('Sites are saved to this browser. Use a private link to open one on another device.')}
            </p>
          </div>
          <div className="flex shrink-0 gap-2">
            <button type="button" className="btn btn-primary" onClick={onCreate}>{t('New site')}</button>
            <button type="button" className="btn" onClick={onClose}>{t('Close')}</button>
          </div>
        </header>
        <div className="max-h-[60vh] space-y-2 overflow-y-auto p-5">
          {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
          {projects?.length === 0 && <p className="text-sm text-stone-500">{t('No saved sites in this browser yet.')}</p>}
          {projects?.map((project) => (
            <article key={project.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-line p-3">
              <div className="min-w-[12rem] flex-1">
                <input
                  dir="auto"
                  aria-label={t('Site name')}
                  defaultValue={project.name}
                  maxLength={120}
                  className="w-full rounded border border-transparent px-1 font-medium outline-none hover:border-line focus:border-ink"
                  onBlur={(event) => void rename(project, event.target.value)}
                />
                <p className="px-1 text-xs text-stone-500">
                  {project.id === currentId ? `${t('Open now')} · ` : ''}
                  {project.url ? `${t('Published')} · ` : ''}
                  {new Date(project.updated_at).toLocaleString()}
                </p>
              </div>
              <button type="button" className="btn" disabled={project.id === currentId} onClick={() => onOpen(project.id)}>{t('Open')}</button>
              <button type="button" className="btn" onClick={() => void copyLink(project)}>{t('Private link')}</button>
              <button type="button" className="btn text-red-700" onClick={() => void remove(project)}>{t('Delete')}</button>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}
