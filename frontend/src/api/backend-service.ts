import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ── 批量认领署名 ─────────────────────────────────────────────

export type AttributionResult = {
  ok: boolean
  message: string
  entry?: any
  batch?: any
  certificate?: any
  slips?: any[]
  items?: any[]
  total?: number
  [key: string]: unknown
}

async function attributionGet(path: string): Promise<AttributionResult> {
  const response = await request(`/api/attribution${path}`)
  return await response.json()
}

async function attributionPost(path: string, body: unknown = {}): Promise<AttributionResult> {
  const response = await request(`/api/attribution${path}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export const attributionApi = {
  listBatches: () => attributionGet('/batches'),
  getBatch: (batchNo: string) => attributionGet(`/batches/${encodeURIComponent(batchNo)}`),
  createBatch: (values: Record<string, string>, items: Record<string, string>[]) =>
    attributionPost('/batches', { values, items }),
  confirmBatch: (batchNo: string) => attributionPost(`/batches/${encodeURIComponent(batchNo)}/confirm`),
  resendBatch: (batchNo: string) => attributionPost(`/batches/${encodeURIComponent(batchNo)}/resend`),
  reconcile: (batchNo: string) => attributionGet(`/batches/${encodeURIComponent(batchNo)}/reconcile`),
  respond: (batchNo: string, regNo: string, artisan: string, action: string, remark = '') =>
    attributionPost(`/batches/${encodeURIComponent(batchNo)}/items/${encodeURIComponent(regNo)}/respond`, { artisan, action, remark }),
  claim: (batchNo: string, regNo: string, artisan: string, remark = '') =>
    attributionPost(`/batches/${encodeURIComponent(batchNo)}/items/${encodeURIComponent(regNo)}/claim`, { artisan, remark }),
  resolve: (batchNo: string, regNo: string, artisan: string, remark = '') =>
    attributionPost(`/batches/${encodeURIComponent(batchNo)}/items/${encodeURIComponent(regNo)}/resolve`, { artisan, remark }),
  groupCertificate: (batchNo: string) =>
    attributionPost(`/batches/${encodeURIComponent(batchNo)}/certificates/group`, { purpose: '正式出具' }),
  singleCertificate: (batchNo: string, regNo: string) =>
    attributionPost(`/batches/${encodeURIComponent(batchNo)}/items/${encodeURIComponent(regNo)}/certificate`, { purpose: '送展' }),
  slips: (artisan: string) => attributionGet(`/slips?artisan=${encodeURIComponent(artisan)}`),
  certificates: (batchNo: string) => attributionGet(`/certificates?batch_no=${encodeURIComponent(batchNo)}`),
}
