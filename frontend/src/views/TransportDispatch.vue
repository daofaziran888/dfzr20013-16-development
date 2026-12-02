<template>
  <section class="page dispatch-page" data-testid="transport-dispatch">
    <header class="page-head">
      <div>
        <h2>婚车调度 · 跨车批次换乘</h2>
        <p class="page-desc">
          批量处理多条待乘记录的换车申请，座位与行李一起核查；换车回执驱动排期闸口判断迎宾合影能否放行。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-dispatch" type="button" @click="reload">刷新调度台</button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <!-- 一、车辆容量与发车控制 -->
    <h3 class="section-title">车辆容量与发车核查</h3>
    <div class="vehicle-grid">
      <article v-for="vehicle in vehicles" :key="vehicle.id" class="vehicle-card"
               :data-testid="`vehicle-${vehicle.id}`"
               :class="{ over: vehicle.空余座位 < 0 || vehicle.空余行李 < 0, departed: isDeparted(vehicle.车辆状态) }">
        <header class="vehicle-head">
          <div>
            <strong>{{ vehicle.登记编号 }} · {{ vehicle.车辆型号 }}</strong>
            <span class="muted">{{ vehicle.司机安排 }} ｜ {{ vehicle.接送路线 }} ｜ 预计 {{ vehicle.到达时间 }}</span>
          </div>
          <span class="status-tag" :class="`tag-${vehicle.车辆状态}`">{{ vehicle.车辆状态 }}</span>
        </header>
        <div class="capacity-row">
          <div>
            <span class="muted">座位</span>
            <strong :class="{ warn: vehicle.空余座位 < 0 }">
              {{ vehicle.已占座位 }}/{{ vehicle.座位容量 }}（余 {{ vehicle.空余座位 }}）
            </strong>
          </div>
          <div>
            <span class="muted">行李</span>
            <strong :class="{ warn: vehicle.空余行李 < 0 }">
              {{ vehicle.已占行李 }}/{{ vehicle.行李容量 }}（余 {{ vehicle.空余行李 }}）
            </strong>
          </div>
        </div>
        <ul class="manifest">
          <li v-for="person in vehicle.车上名单" :key="person.ride_id">
            {{ person.宾客姓名 }}
            <span class="muted">{{ person.乘车分组 }} · {{ person.行李件数 }} 件 · v{{ person.安排版本 }} · {{ person.状态 }}</span>
          </li>
        </ul>
        <p v-if="vehicle.待乘未到.length" class="waiting-line">
          待乘未到：<strong>{{ vehicle.待乘未到.map((p) => p.宾客姓名).join('、') }}</strong>
        </p>
        <div class="vehicle-actions">
          <button class="btn" type="button" :data-testid="`readiness-${vehicle.id}`" @click="checkReadiness(vehicle.id)">
            查能否发车
          </button>
          <button class="btn primary" type="button" :disabled="isDeparted(vehicle.车辆状态)"
                  :data-testid="`depart-${vehicle.id}`" @click="departVehicle(vehicle)">
            发车
          </button>
          <button class="btn" type="button" :disabled="vehicle.车辆状态 !== '已出发'"
                  :data-testid="`arrival-${vehicle.id}`" @click="arrive(vehicle.id)">
            登记抵达
          </button>
        </div>
      </article>
    </div>

    <!-- 二、批次换乘 -->
    <h3 class="section-title">跨车批次换乘单</h3>
    <form class="batch-form" @submit.prevent="submitBatch">
      <label class="batch-line">
        <span>批次号（留空自动生成；同号重复提交只确认一次）</span>
        <input v-model="batchNo" data-testid="batch-no" placeholder="例如 TB-20261202-01" />
      </label>
      <div v-for="(line, index) in batchLines" :key="index" class="batch-line-row">
        <label>
          <span>待乘记录 ride_id</span>
          <input v-model.number="line.ride_id" type="number" min="1" required
                 :data-testid="`batch-ride-${index}`" />
        </label>
        <label>
          <span>目标车辆 id</span>
          <input v-model.number="line.target_vehicle_id" type="number" min="1" required
                 :data-testid="`batch-target-${index}`" />
        </label>
        <button class="btn ghost" type="button" :disabled="batchLines.length === 1"
                @click="batchLines.splice(index, 1)">删除</button>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" data-testid="add-batch-line" @click="addBatchLine">再加一条换乘</button>
        <button class="btn primary" type="button" data-testid="fill-scene" @click="fillScene">
          填入四人换乘场景
        </button>
        <button class="btn primary" type="submit" data-testid="submit-batch">提交批次换乘</button>
      </div>
    </form>

    <!-- 三、待乘记录与未接到补办 -->
    <h3 class="section-title">待乘记录（未接到者可查下一个安排并补办）</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>ride_id</th><th>宾客</th><th>分组</th><th>车辆</th><th>行李</th>
            <th>状态</th><th>版本</th><th>换车批次</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="ride in rides" :key="ride.id" :data-testid="`ride-${ride.id}`"
              :data-status="ride.状态">
            <td>{{ ride.id }}</td>
            <td>{{ ride.宾客姓名 }}</td>
            <td>{{ ride.乘车分组 }}</td>
            <td>{{ vehicleLabel(ride.车辆id) }}</td>
            <td>{{ ride.行李件数 }}</td>
            <td><span class="status-tag" :class="`tag-${ride.状态}`">{{ ride.状态 }}</span></td>
            <td>v{{ ride.安排版本 }}</td>
            <td>{{ ride.换车批次号 ?? '—' }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="lookupNext(ride.id)">查下一个安排</button>
              <button v-if="ride.状态 === '未接到'" class="link" type="button"
                      @click="openReassign(ride)">补办改派</button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 四、批次回执 -->
    <h3 class="section-title">换车调度回执</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>批次号</th><th>提交时间</th><th>申请/确认/未换成</th><th>批次状态</th><th>逐人回执</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="batch in batches" :key="batch.id" :data-testid="`batch-${batch.id}`">
            <td>{{ batch.批次号 }}</td>
            <td>{{ batch.提交时间 }}</td>
            <td>{{ batch.申请人数 }} / {{ batch.确认人数 }} / {{ batch.未换成人数 }}</td>
            <td><span class="status-tag" :class="batchTagClass(batch.批次状态)">{{ batch.批次状态 }}</span></td>
            <td>
              <p v-for="receipt in batch.换车回执" :key="receipt.回执编号"
                 class="receipt-line" :data-result="receipt.结果">
                <strong>{{ receipt.宾客姓名 ?? receipt.ride_id }}</strong>
                （#{{ receipt.ride_id }}）→ 车{{ receipt.目标车辆id }}：
                <span :class="receipt.结果 === '已确认' ? 'ok-text' : 'error-text'">{{ receipt.结果 }}</span>
                <template v-if="receipt.原因">（{{ receipt.原因 }}）</template>
              </p>
            </td>
          </tr>
          <tr v-if="!batches.length">
            <td colspan="5" class="empty-state">尚无批次换乘单</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 五、排期闸口 -->
    <h3 class="section-title">排期统筹 · 实际抵达前置条件</h3>
    <div class="gate-grid">
      <article v-for="gate in gates" :key="gate.id" class="gate-card"
               :data-testid="`gate-${gate.id}`" :class="{ blocked: !gate.可放行 }">
        <header class="vehicle-head">
          <strong>{{ gate.排期任务名称 }}（{{ gate.乘车分组 }}）</strong>
          <span class="status-tag" :class="`tag-${gate.闸口状态}`">{{ gate.闸口状态 }}</span>
        </header>
        <p class="muted">应到 {{ gate.应到人数 }} 人，已抵达 {{ gate.已抵达人数 }} 人
          ｜ 依据：{{ gate.最近回执依据 ?? '暂无' }} ｜ 更新：{{ gate.更新时间 ?? '—' }}</p>
        <p v-if="gate.可放行" class="ok-text">
          前置条件已到齐，放行时间 {{ gate.放行时间 }}，依赖环节可启动。
        </p>
        <div v-else>
          <p class="error-text">未到齐，暂停环节：{{ gate.暂停环节.join('、') }}</p>
          <ul class="manifest">
            <li v-for="person in gate.未到人员" :key="person.ride_id">
              {{ person.宾客姓名 }}
              <span class="muted">{{ person.状态 }} · {{ person.车辆登记编号 ?? `车${person.车辆id}` }}
                · 预计 {{ person.车辆预计到达 ?? '—' }}</span>
            </li>
          </ul>
        </div>
        <button class="btn" type="button" :data-testid="`gate-check-${gate.id}`" @click="checkGate(gate.id)">
          核验放行条件
        </button>
      </article>
    </div>

    <!-- 补办改派弹窗 -->
    <div v-if="reassignTarget" class="modal-backdrop" data-testid="reassign-modal">
      <form class="modal" @submit.prevent="confirmReassign">
        <h3>未接到补办改派 · {{ reassignTarget.宾客姓名 }}</h3>
        <p class="muted">仅可改派至仍有空席且行李舱满足的未出发车辆，已更新的安排不会被覆盖。</p>
        <label class="create-field">
          <span>目标车辆 id</span>
          <select v-model.number="reassignVehicleId" data-testid="reassign-select">
            <option v-for="option in reassignOptions" :key="option.车辆id" :value="option.车辆id">
              {{ option.登记编号 }}（余座 {{ option.空余座位 }}，余行李 {{ option.空余行李 }}，预计 {{ option.预计到达 }}）
            </option>
          </select>
        </label>
        <p v-if="!reassignOptions.length" class="error-text">当前没有有资格的备选车辆。</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="reassignTarget = null">取消</button>
          <button class="btn primary" type="submit" :disabled="!reassignVehicleId">确认改派</button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>调度台数据每次操作后自动刷新</span>
      <span v-if="noticeMessage" class="ok-text">{{ noticeMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  checkGate as apiCheckGate,
  depart,
  getReadiness,
  listBatches,
  listGates,
  listRides,
  listVehicles,
  markArrival,
  nextArrangement,
  reassignMissing,
  submitTransferBatch,
} from '@/api/transport-dispatch'
import type {
  ArrangementOption,
  Gate,
  Ride,
  TransferBatch,
  VehicleSnapshot,
} from '@/api/transport-dispatch'

const vehicles = ref<VehicleSnapshot[]>([])
const rides = ref<Ride[]>([])
const batches = ref<TransferBatch[]>([])
const gates = ref<Gate[]>([])
const errorMessage = ref('')
const noticeMessage = ref('')
const batchNo = ref('')
const batchLines = ref([{ ride_id: undefined as number | undefined, target_vehicle_id: undefined as number | undefined }])
const reassignTarget = ref<Ride | null>(null)
const reassignVehicleId = ref<number | undefined>(undefined)
const reassignOptions = ref<ArrangementOption[]>([])

const DEPARTED_STATUSES = new Set(['已出发', '已抵达'])

function isDeparted(status: string): boolean {
  return DEPARTED_STATUSES.has(status)
}

function vehicleLabel(vehicleId: number): string {
  const vehicle = vehicles.value.find((item) => item.id === vehicleId)
  return vehicle ? `${vehicle.登记编号}（#${vehicleId}）` : `车#${vehicleId}`
}

function batchTagClass(status: string): string {
  if (status === '全部完成') return 'tag-已放行'
  if (status === '部分完成') return 'tag-挂起'
  return 'tag-等待中'
}

function addBatchLine(): void {
  batchLines.value.push({ ride_id: undefined, target_vehicle_id: undefined })
}

function fillScene(): void {
  batchNo.value = 'TB-SCENE-01'
  batchLines.value = [1, 2, 3, 4].map((rideId) => ({ ride_id: rideId, target_vehicle_id: 2 }))
}

async function reload(): Promise<void> {
  errorMessage.value = ''
  try {
    const [vehicleRows, rideRows, batchRows, gateRows] = await Promise.all([
      listVehicles(), listRides(), listBatches(), listGates(),
    ])
    vehicles.value = vehicleRows
    rides.value = rideRows
    batches.value = batchRows
    gates.value = gateRows
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '调度台数据读取失败'
  }
}

async function submitBatch(): Promise<void> {
  errorMessage.value = ''
  noticeMessage.value = ''
  const requests = batchLines.value
    .filter((line) => line.ride_id && line.target_vehicle_id)
    .map((line) => ({ ride_id: Number(line.ride_id), target_vehicle_id: Number(line.target_vehicle_id) }))
  if (!requests.length) {
    errorMessage.value = '请至少填写一条有效的换乘记录'
    return
  }
  try {
    const result = await submitTransferBatch({
      requests, batch_no: batchNo.value || undefined,
    })
    noticeMessage.value = result.幂等命中
      ? `幂等命中：${result.message}`
      : result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '批次换乘提交失败'
  }
}

async function checkReadiness(vehicleId: number): Promise<void> {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const readiness = await getReadiness(vehicleId)
    if (readiness.能否发车) {
      noticeMessage.value = `车辆 #${vehicleId} 容量核查通过，可以发车`
    } else {
      errorMessage.value = readiness.结论
        ?? `车辆 #${vehicleId} 暂不能发车：${(readiness.阻塞原因 ?? []).join('；')}`
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '发车核查失败'
  }
}

async function departVehicle(vehicle: VehicleSnapshot): Promise<void> {
  errorMessage.value = ''
  noticeMessage.value = ''
  const abandonIds = vehicle.待乘未到.map((person) => person.ride_id)
  const tip = abandonIds.length
    ? `车辆仍有 ${abandonIds.length} 位待乘宾客未到。确认放弃等候并按未接到落单发车？`
    : `确认 ${vehicle.登记编号} 现在发车？发车后名单与时间锁定不可改。`
  if (!window.confirm(tip)) return
  try {
    const result = await depart(vehicle.id, { abandon_ride_ids: abandonIds })
    if (!result.ok) {
      errorMessage.value = result.message
    } else {
      noticeMessage.value = result.message
    }
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '发车操作失败'
  }
}

async function arrive(vehicleId: number): Promise<void> {
  errorMessage.value = ''
  try {
    const result = await markArrival(vehicleId)
    if (!result.ok) errorMessage.value = result.message
    else noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '抵达登记失败'
  }
}

async function lookupNext(rideId: number): Promise<void> {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await nextArrangement(rideId)
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    noticeMessage.value = result['下一个有资格的安排']
      ? `${result.宾客姓名} 的首选备选：${result['下一个有资格的安排'].登记编号}`
      : `${result.宾客姓名} 当前没有有资格的备选车辆`
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '备选安排查询失败'
  }
}

async function openReassign(ride: Ride): Promise<void> {
  errorMessage.value = ''
  reassignTarget.value = ride
  reassignVehicleId.value = undefined
  reassignOptions.value = []
  try {
    const result = await nextArrangement(ride.id)
    reassignOptions.value = result.全部候选 ?? []
    reassignVehicleId.value = result['下一个有资格的安排']?.车辆id
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '备选安排读取失败'
  }
}

async function confirmReassign(): Promise<void> {
  if (!reassignTarget.value || !reassignVehicleId.value) return
  errorMessage.value = ''
  try {
    const result = await reassignMissing(reassignTarget.value.id, reassignVehicleId.value)
    if (!result.ok) {
      errorMessage.value = result.message
      return
    }
    noticeMessage.value = result.message
    reassignTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补办改派失败'
  }
}

async function checkGate(gateId: number): Promise<void> {
  errorMessage.value = ''
  noticeMessage.value = ''
  try {
    const result = await apiCheckGate(gateId)
    noticeMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '闸口核验失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.dispatch-page { display: block; }
.section-title { margin: 20px 0 8px; font-size: 15px; }
.muted { color: #667085; font-size: 12px; font-weight: 400; }
.warn { color: #b42318; }
.ok-text { color: #027a48; font-size: 13px; }
.vehicle-grid, .gate-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }
.vehicle-card, .gate-card {
  background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 12px;
}
.vehicle-card.over { border-color: #b42318; }
.vehicle-card.departed { background: #f8fafc; }
.vehicle-head { display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; }
.capacity-row { display: flex; gap: 16px; margin: 8px 0; }
.manifest { list-style: none; margin: 0; padding: 0; font-size: 12px; }
.manifest li { padding: 3px 0; border-bottom: 1px dashed #eef0f3; }
.waiting-line { font-size: 12px; margin: 6px 0; color: #b54708; }
.vehicle-actions { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
.status-tag {
  display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px;
  background: #eef2ff; color: #3538cd; white-space: nowrap;
}
.tag-待发车, .tag-等待中 { background: #f2f4f7; color: #475467; }
.tag-已出发 { background: #fffaeb; color: #b54708; }
.tag-已抵达, .tag-已放行 { background: #ecfdf3; color: #027a48; }
.tag-挂起 { background: #fef3f2; color: #b42318; }
.tag-待乘, .tag-未接到 { background: #fef3f2; color: #b42318; }
.tag-已登车 { background: #eff8ff; color: #175cd3; }
.batch-form { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
.batch-line, .batch-line-row label { display: block; font-size: 12px; color: #667085; }
.batch-line input { width: 100%; box-sizing: border-box; margin-top: 4px; }
.batch-line-row { display: flex; gap: 12px; align-items: flex-end; margin: 8px 0; }
.batch-line-row input { margin-top: 4px; }
.receipt-line { margin: 2px 0; font-size: 12px; }
.gate-card.blocked { border-color: #fda29b; }
.gate-card .btn { margin-top: 8px; }
input, select { border: 1px solid var(--border); border-radius: 6px; padding: 7px 8px; }
</style>
