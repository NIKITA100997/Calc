import { api } from './api'

type Pending = { batchId: number; itemId: number; kind: 'print' | 'pack'; invoice?: string; door?: string }
export type AssemblySyncConflict = Pending & { reason: string }
type LabelItem = { id: number; png_revision?: string; pdf_revision?: string; printed_count?: number; packed_at?: string | null }
const root = '/assembly-offline-data/'
const dataUrl = (key: string) => new URL(root + key, location.origin).href
export const assemblyPrintFormat = () => /Android|iPad|iPhone|Mobile/i.test(navigator.userAgent)
  ? 'png' as const : 'pdf' as const
export const offlineLabelKey = (batchId: number, item: LabelItem, format = assemblyPrintFormat()) => {
  const revision = item[`${format}_revision`]
  return `${batchId}/${item.id}/${format}${revision ? '/' + revision : ''}`
}

export function assemblyOfflineStore() {
  if (!('caches' in window)) return null
  const user = JSON.parse(localStorage.getItem('calc_dev_user') || 'null')
  if (!user?.id) return null
  const key = 'assembly-pending-' + user.id
  const cache = () => caches.open('assembly-data-v1-' + user.id)
  const pending = (): Pending[] => JSON.parse(localStorage.getItem(key) || '[]')
  const same = (a: Pending, b: Pending) => a.batchId === b.batchId && a.itemId === b.itemId && a.kind === b.kind
  return {
    userId: user.id as number,
    pending,
    enqueue(event: Pending) {
      const records = pending()
      if (!records.some((record) => same(record, event))) {
        localStorage.setItem(key, JSON.stringify([...records, event]))
      }
    },
    acknowledge(event: Pending) {
      localStorage.setItem(key, JSON.stringify(pending().filter((record) => !same(record, event))))
    },
    async read(key: string) {
      return (await cache()).match(dataUrl(key))
    },
    async write(key: string, content: BodyInit) {
      await (await cache()).put(dataUrl(key), new Response(content))
    },
    async prune(active: Set<number>) {
      const db = await cache()
      const keep = new Set([...active, ...pending().map((event) => event.batchId)])
      for (const request of await db.keys()) {
        const batch = Number(new URL(request.url).pathname.slice(root.length).split('/')[0])
        if (Number.isInteger(batch) && !keep.has(batch)) await db.delete(request)
      }
    },
    async pruneLabelVersions(batchId: number, currentKeys: Set<string>) {
      const db = await cache()
      if (pending().some((event) => event.batchId === batchId)) return
      for (const request of await db.keys()) {
        const key = new URL(request.url).pathname.slice(root.length)
        if (key.startsWith(`${batchId}/`) && ['png', 'pdf'].includes(key.split('/')[2]) && !currentKeys.has(key)) {
          await db.delete(request)
        }
      }
    },
  }
}

export async function readOfflineBatch(batchId: number) {
  const store = assemblyOfflineStore()
  const detail = await (await store?.read(`${batchId}/detail`))?.json()
  if (!detail || !store) return null
  for (const event of store.pending().filter((entry) => entry.batchId === batchId)) {
    const item = detail.items.find((entry: any) => entry.id === event.itemId)
    if (!item) continue
    if (event.kind === 'print') item.printed_count = Math.max(1, item.printed_count || 0)
    item.packed_at = item.packed_at || 'pending'
  }
  return detail
}

export async function updateOfflineBatch(batch: { id: number; items: LabelItem[]; order_stage?: string | null }) {
  const store = assemblyOfflineStore()
  const key = `${batch.id}/detail`
  const cached = await (await store?.read(key))?.json()
  if (!store || !cached) return
  if (batch.order_stage !== undefined) cached.order_stage = batch.order_stage
  const latest = new Map(batch.items.map((item) => [item.id, item]))
  for (const item of cached.items) {
    const updated = latest.get(item.id)
    if (updated) {
      item.printed_count = updated.printed_count
      item.packed_at = updated.packed_at
    }
  }
  await store.write(key, JSON.stringify(cached))
}

export async function syncAssemblyOffline(refreshShell = false) {
  const store = assemblyOfflineStore()
  if (!store) return []
  if (refreshShell && 'serviceWorker' in navigator) {
    await navigator.serviceWorker.register('/assembly-worker.js')
    await navigator.serviceWorker.ready
    const shell = await caches.open('assembly-shell-v1')
    const loadedAssets = performance.getEntriesByType('resource').map((entry) => entry.name).filter((entry) => {
      const url = new URL(entry)
      return url.origin === location.origin && url.pathname.startsWith('/assets/')
    })
    await shell.addAll([...new Set(loadedAssets), '/assembly'])
  }
  const checkSession = () => {
    if (assemblyOfflineStore()?.userId !== store.userId) throw new Error('Assembly session changed')
  }
  const conflicts: AssemblySyncConflict[] = []
  for (const event of store.pending()) {
    checkSession()
    try {
      const action = event.kind === 'print' ? 'offline-print' : 'packed'
      await api.post(`/api/labels/batches/${event.batchId}/items/${event.itemId}/${action}`, {}, { timeout: 8000 })
      store.acknowledge(event)
    } catch (error: any) {
      if (error.response?.status !== 409 && error.response?.status !== 404) throw error
      const detail = error.response.data?.detail
      conflicts.push({ ...event, reason: typeof detail === 'string' ? detail : 'Сервер не принял отметку' })
    }
  }
  checkSession()
  const { data: active } = await api.get<any[]>('/api/labels/batches/offline-active', { timeout: 8000 })
  const ids = new Set<number>(active.map((batch) => batch.id))
  const prepared: any[] = []
  const previous = (await (await store.read('index'))?.json() || []) as any[]
  const format = assemblyPrintFormat()
  for (const batch of active) {
    checkSession()
    const { data: detail } = await api.get(`/api/labels/batches/${batch.id}`, { timeout: 8000 })
    const currentKeys = new Set<string>()
    for (const item of detail.items) {
      const revision = item[`${format}_revision`]
      if (!revision) throw new Error('Missing label revision')
      const key = offlineLabelKey(batch.id, item, format)
      currentKeys.add(key)
      if (await store.read(key)) continue
      checkSession()
      const { data } = await api.get(`/api/labels/batches/${batch.id}/items/${item.id}/${format}`, {
        responseType: 'blob', timeout: 10000, params: { revision },
      })
      await store.write(key, data)
    }
    await store.write(`${batch.id}/detail`, JSON.stringify(detail))
    await store.pruneLabelVersions(batch.id, currentKeys)
    prepared.push(batch)
    const ready = new Set(prepared.map((entry) => entry.id))
    await store.write('index', JSON.stringify([...prepared, ...previous.filter((entry) => ids.has(entry.id) && !ready.has(entry.id))]))
  }
  await store.write('index', JSON.stringify(prepared))
  await store.prune(ids)
  return conflicts
}
