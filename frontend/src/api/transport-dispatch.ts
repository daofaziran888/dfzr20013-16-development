import { fetchJson, request } from './client'

/** 婚车调度 · 跨车批次换乘领域接口封装。 */

export type VehicleManifestItem = {
  ride_id: number
  宾客姓名: string
  乘车分组: string
  状态: string
  行李件数: number
  安排版本: number
}

export type VehicleSnapshot = {
  id: number
  登记编号: string
  车辆型号: string
  司机安排: string
  座位容量: number
  行李容量: number
  车辆状态: string
  接送路线: string
  到达时间: string
  已占座位: number
  空余座位: number
  已占行李: number
  空余行李: number
  车上名单: VehicleManifestItem[]
  待乘未到: VehicleManifestItem[]
}

export type Ride = {
  id: number
  宾客姓名: string
  乘车分组: string
  车辆id: number
  行李件数: number
  状态: string
  安排版本: number
  换车批次号: string | null
  登车时间: string | null
  抵达时间: string | null
  备注: string
  备选安排?: ArrangementOption[]
}

export type ArrangementOption = {
  车辆id: number
  登记编号: string
  车辆型号: string
  司机安排: string
  预计到达: string
  空余座位: number
  空余行李: number
}

export type TransferReceipt = {
  回执编号: string
  ride_id: number
  宾客姓名?: string
  乘车分组?: string
  源车辆id?: number
  目标车辆id: number
  行李件数?: number
  安排版本?: number
  结果: string
  原因: string
  换车时间?: string
  目标空余座位?: number
  目标空余行李?: number
}

export type TransferBatch = {
  id: number
  批次号: string
  提交时间: string
  经办人: string
  申请人数: number
  确认人数: number
  未换成人数: number
  批次状态: string
  换车回执: TransferReceipt[]
}

export type Gate = {
  id: number
  排期任务名称: string
  乘车分组: string
  闸口状态: string
  应到人数: number
  已抵达人数: number
  受控环节: string[]
  未到人员: Array<{
    ride_id: number
    宾客姓名: string
    状态: string
    车辆id: number
    车辆登记编号?: string
    车辆预计到达?: string
    安排版本: number
    换车批次号: string | null
  }>
  最近回执依据: string | null
  更新时间: string | null
  放行时间: string | null
  可放行: boolean
  暂停环节: string[]
}

export type Readiness = {
  ok: boolean
  车辆id?: number
  能否发车?: boolean
  结论?: string
  阻塞原因?: string[]
  车辆状态?: string
  已占座位?: number
  座位容量?: number
  已占行李?: number
  行李容量?: number
  车上名单?: VehicleManifestItem[]
  待乘未到?: VehicleManifestItem[]
  出发记录?: Departure
  message?: string
}

export type Departure = {
  id: number
  车辆id: number
  登记编号: string
  出发时间: string
  实发人数: number
  实际人员: VehicleManifestItem[]
  未接到人员: Array<{
    ride_id: number
    宾客姓名: string
    乘车分组: string
    行李件数: number
    下一个有资格的安排: ArrangementOption | null
  }>
  座位占用: number
  座位容量: number
  行李占用: number
  行李容量: number
}

type ListEnvelope<T> = { items: T[] }
type BatchResponse = { ok: boolean; 幂等命中?: boolean; message: string; batch: TransferBatch }
type SimpleResponse = { ok: boolean; message: string; [key: string]: unknown }

const BASE = '/api/transport-dispatch'

export async function listVehicles(): Promise<VehicleSnapshot[]> {
  return (await fetchJson<ListEnvelope<VehicleSnapshot>>(`${BASE}/vehicles`)).items
}

export async function listRides(filters: Record<string, string | number> = {}): Promise<Ride[]> {
  const query = new URLSearchParams(
    Object.entries(filters).map(([key, value]) => [key, String(value)]),
  )
  const suffix = query.toString() ? `?${query}` : ''
  return (await fetchJson<ListEnvelope<Ride>>(`${BASE}/rides${suffix}`)).items
}

export async function listBatches(): Promise<TransferBatch[]> {
  return (await fetchJson<ListEnvelope<TransferBatch>>(`${BASE}/transfer-batches`)).items
}

export async function listGates(): Promise<Gate[]> {
  return (await fetchJson<ListEnvelope<Gate>>(`${BASE}/gates`)).items
}

export async function getReadiness(vehicleId: number): Promise<Readiness> {
  return fetchJson<Readiness>(`${BASE}/vehicles/${vehicleId}/readiness`)
}

export async function nextArrangement(
  rideId: number,
): Promise<SimpleResponse & { 下一个有资格的安排: ArrangementOption | null; 全部候选: ArrangementOption[] }> {
  return fetchJson(`${BASE}/rides/${rideId}/next-arrangement`)
}

export async function submitTransferBatch(payload: {
  requests: Array<{ ride_id: number; target_vehicle_id: number }>
  batch_no?: string
  operator?: string
}): Promise<BatchResponse> {
  const response = await request(`${BASE}/transfer-batches`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return (await response.json()) as BatchResponse
}

export async function depart(
  vehicleId: number,
  payload: { departed_at?: string; abandon_ride_ids?: number[] },
): Promise<SimpleResponse & { departure?: Departure }> {
  const response = await request(`${BASE}/vehicles/${vehicleId}/departure`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return (await response.json()) as SimpleResponse & { departure?: Departure }
}

export async function markArrival(
  vehicleId: number,
  arrivedAt?: string,
): Promise<SimpleResponse> {
  const response = await request(`${BASE}/vehicles/${vehicleId}/arrival`, {
    method: 'POST',
    body: JSON.stringify({ arrived_at: arrivedAt ?? null }),
  })
  return (await response.json()) as SimpleResponse
}

export async function reassignMissing(
  rideId: number,
  targetVehicleId: number,
): Promise<SimpleResponse> {
  const response = await request(`${BASE}/rides/${rideId}/reassign`, {
    method: 'POST',
    body: JSON.stringify({ target_vehicle_id: targetVehicleId }),
  })
  return (await response.json()) as SimpleResponse
}

export async function checkGate(gateId: number): Promise<SimpleResponse & { gate: Gate; 可放行: boolean }> {
  const response = await request(`${BASE}/gates/${gateId}/check`, { method: 'POST' })
  return (await response.json()) as SimpleResponse & { gate: Gate; 可放行: boolean }
}
