import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  DeviceDetailBundle,
  EntryRow,
  PageResult,
  OverviewResult,
  WorkflowActionResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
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

// ── 追踪设备：部署交接 / 接机核验 / 部署履历 ──────────────────────────────

async function postWorkflow<T = WorkflowActionResult>(path: string, body: Record<string, unknown> = {}): Promise<T> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (!response.ok) {
    throw new Error(`接口返回 ${response.status}，操作未完成`)
  }
  return (await response.json()) as T
}

export async function getDeviceDetail(deviceId: number): Promise<DeviceDetailBundle> {
  const response = await request(`/api/tracking_device/${deviceId}/detail`)
  if (!response.ok) throw new Error('设备详情读取失败')
  return (await response.json()) as DeviceDetailBundle
}

export function createPickupOrder(
  deviceId: number,
  values: Record<string, unknown>,
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/pickups`, values)
}

export function verifyPickupOrder(
  deviceId: number,
  orderId: number,
  values: Record<string, string>,
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/pickups/${orderId}/verify`, values)
}

export function cancelPickupOrder(
  deviceId: number,
  orderId: number,
  values: Record<string, string> = {},
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/pickups/${orderId}/cancel`, values)
}

export function confirmDeployment(
  deviceId: number,
  payload: Record<string, unknown>,
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/deployments/confirm`, payload)
}

export function handoverDevice(
  deviceId: number,
  payload: Record<string, unknown>,
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/handover`, payload)
}

export function recordDeployment(
  deviceId: number,
  payload: Record<string, unknown>,
): Promise<WorkflowActionResult> {
  return postWorkflow(`/api/tracking_device/${deviceId}/deployments`, payload)
}
