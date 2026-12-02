<template>
  <section class="device-detail" data-testid="device-detail-page">
    <div class="dd-crumb">
      <RouterLink to="/tracking_device" data-testid="back-to-device-list">← 返回追踪设备工作台</RouterLink>
    </div>

    <header class="dd-head">
      <div>
        <h2>设备详情 · {{ bundle?.device.设备编号 ?? `设备#${deviceId}` }}</h2>
        <p class="dd-desc">
          部署履历保留每次部署独立的编号、生效范围与实际佩戴对象；接机核验单按组别留痕，
          可办理现场凭据同步与跨物种实地交接。
        </p>
      </div>
      <div class="dd-head-actions">
        <button class="btn" type="button" data-testid="detail-reload" :disabled="loading" @click="loadDetail">刷新详情</button>
      </div>
    </header>

    <p v-if="notice" class="dd-message" :class="notice.kind === 'ok' ? 'msg-ok' : 'msg-err'"
       data-testid="detail-message" role="status">{{ notice.text }}</p>
    <p v-if="loading" class="empty-state">正在加载设备详情…</p>
    <p v-else-if="loadError" class="error-text" data-testid="detail-load-error">{{ loadError }}</p>

    <template v-if="bundle">
      <!-- 当前设备档案 -->
      <section class="dd-card" data-testid="device-summary">
        <h3>当前设备档案</h3>
        <dl class="dd-grid">
          <div v-for="field in deviceInfoFields" :key="field" class="dd-field">
            <dt>{{ field }}</dt>
            <dd>{{ display(bundle.device[field]) }}</dd>
          </div>
          <div class="dd-field">
            <dt>当前状态</dt>
            <dd>
              <span class="status-badge" :class="`status-${String(bundle.device.status).replace(/\s/g, '-')}`"
                    data-testid="device-current-status">{{ bundle.device.status }}</span>
            </dd>
          </div>
        </dl>
        <div class="device-quick-actions">
          <button class="btn" type="button" data-testid="mark-normal-device"
                  :disabled="pendingKey !== ''" @click="genericDeviceAction('标记正常')">标记信号正常</button>
          <button class="btn action-warn-btn" type="button" data-testid="recycle-device"
                  :disabled="pendingKey !== ''" @click="genericDeviceAction('回收设备')">回收设备</button>
        </div>
      </section>

      <!-- 在途挂接冲突提示 -->
      <section v-if="unsyncedVerified.length" class="dd-card conflict-card" data-testid="detail-conflict">
        <h3>⚠ 在途挂接待处置</h3>
        <p>
          {{ unsyncedVerified.map((o) => `${o.接领组别}「${o.接机单号}」已完成现场核验（凭据 ${o.核验凭据编号 || '已留痕'}）`).join('；') }}，
          但确认结果尚未同步为当前部署。若设备实际已转交该组，请办理实地交接；若预约最终未执行，请在对应接机单上核销。
        </p>
        <button v-if="unsyncedVerified[0]" class="btn primary" type="button"
                :data-testid="`detail-handover-${unsyncedVerified[0].id}`"
                @click="handoverOrder(unsyncedVerified[0])">
          为 {{ unsyncedVerified[0].接领组别 }} 办理实地交接
        </button>
      </section>

      <!-- 两组核对结果 -->
      <section class="dd-card" data-testid="group-reconcile">
        <h3>本轮接领组别核对：谁真正拿到该设备、还能办什么手续</h3>
        <div class="group-grid">
          <article v-for="g in bundle.groups" :key="g.group" class="group-card"
                   :class="{ 'group-winner': g.actually_received }"
                   :data-testid="`group-card-${g.group}`">
            <header class="group-head">
              <strong class="group-name">{{ g.group }}</strong>
              <span class="winner-badge" :class="{ on: g.actually_received }">
                {{ g.actually_received ? '✓ 本轮实际取得设备' : '本轮未取得 / 待处置' }}
              </span>
            </header>
            <dl class="group-dl">
              <dt>实选物种</dt><dd>{{ g.species_name || '—' }}</dd>
              <dt>接机单号</dt><dd class="mono">{{ g.order_no || '—' }}</dd>
              <dt>单据状态</dt><dd>{{ g.order_state || '—' }}</dd>
              <dt>现场凭据</dt><dd class="mono">{{ g.credential_no || '无' }}</dd>
              <dt>当前部署编号</dt><dd class="mono">{{ g.current_deployment_no || '—' }}</dd>
              <dt>实际佩戴对象</dt><dd>{{ g.wearing_object || '—' }}</dd>
            </dl>
            <div class="group-actions">
              <button v-for="a in g.next_actions" :key="a.key" class="btn small" type="button"
                      :data-testid="`group-action-${g.group}-${a.key}`"
                      @click="onProcedure(g, a.key)">{{ a.label }}</button>
            </div>
          </article>
        </div>
        <p v-if="!bundle.groups.length" class="empty-state">该设备暂无接机/交接记录，可在下方登记第一张接机预约单。</p>
      </section>

      <!-- 部署履历 -->
      <section class="dd-card" data-testid="deployment-history">
        <h3>部署履历（此前真实发生的部署均可回查）</h3>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>部署编号</th><th>物种档案</th><th>实际佩戴对象</th><th>接领组别</th>
                <th>生效范围</th><th>状态</th><th>来源 / 凭据</th><th>关联接机单</th><th>记录时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="d in bundle.deployments" :key="d.id"
                  :data-testid="`deployment-row-${d.id}`" :data-status="String(d.状态)">
                <td class="mono strong">{{ d.部署编号 }}</td>
                <td>
                  {{ d.物种名称 }}
                  <span v-if="d.物种档案ID !== undefined && d.物种档案ID !== ''" class="sub">档案#{{ d.物种档案ID }}</span>
                </td>
                <td>{{ d.实际佩戴对象 }}</td>
                <td>{{ d.接领组别 }}</td>
                <td class="nowrap">{{ rangeText(d) }}</td>
                <td>
                  <span class="status-badge" :class="depStatusClass(String(d.状态))"
                        :data-testid="`deployment-status-${d.id}`">{{ d.状态 }}</span>
                </td>
                <td>
                  {{ d.来源 || '—' }}
                  <span v-if="d.凭据编号" class="sub mono">凭据 {{ d.凭据编号 }}</span>
                  <span v-if="d.交接说明" class="sub">{{ d.交接说明 }}</span>
                </td>
                <td class="mono">{{ d.关联接机单号 || '—' }}</td>
                <td class="nowrap">{{ d.记录时间 || '—' }}</td>
              </tr>
              <tr v-if="!bundle.deployments.length">
                <td colspan="9" class="empty-state">暂无部署台账</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <!-- 接机单 -->
      <section class="dd-card" data-testid="pickup-list">
        <h3>接机 / 接领核验单</h3>
        <article v-for="o in bundle.pickup_orders" :key="o.id" class="pickup-card"
                 :data-testid="`pickup-row-${o.id}`" :data-state="o.单据状态">
          <header class="pickup-head">
            <div>
              <strong class="mono">{{ o.接机单号 }}</strong>
              <span class="pickup-group">{{ o.接领组别 }}</span>
              <span class="status-badge" :class="orderStatusClass(o.单据状态)">{{ o.单据状态 }}</span>
            </div>
            <div class="pickup-buttons">
              <button v-if="o.单据状态 === '已预约'" class="btn small primary" type="button"
                      :data-testid="`verify-order-${o.id}`" @click="toggleVerifyForm(o)">
                登记现场完成凭据
              </button>
              <button v-if="o.单据状态 === '已预约' && cancelArmed !== o.id" class="btn small" type="button"
                      :data-testid="`cancel-order-${o.id}`" @click="armCancel(o)">
                确认预约未执行
              </button>
              <template v-if="o.单据状态 === '已预约' && cancelArmed === o.id">
                <span class="cancel-confirm">确认该预约最终未执行？</span>
                <button class="btn small action-warn-btn" type="button"
                        :data-testid="`confirm-cancel-${o.id}`" @click="doCancel(o)">确认核销</button>
                <button class="btn small" type="button" @click="cancelArmed = null">取消</button>
              </template>
              <button v-if="o.单据状态 === '现场已核验'" class="btn small primary" type="button"
                      :data-testid="`confirm-order-${o.id}`" :disabled="pendingKey === `confirm-${o.id}`"
                      @click="confirmOrder(o)">
                同步凭据并确认部署
              </button>
              <button v-if="o.单据状态 === '现场已核验'" class="btn small" type="button"
                      :data-testid="`handover-order-${o.id}`" :disabled="pendingKey === `handover-${o.id}`"
                      @click="handoverOrder(o)">
                办理实地交接
              </button>
            </div>
          </header>
          <dl class="pickup-dl">
            <dt>实选物种档案</dt><dd>{{ o.目标物种 }}<span v-if="o.物种档案ID !== undefined && o.物种档案ID !== ''" class="sub">（档案#{{ o.物种档案ID }}）</span></dd>
            <dt>目标个体</dt><dd>{{ o.目标个体 || '现场确认' }}</dd>
            <dt>预约时间</dt><dd>{{ o.预约时间 || '—' }}</dd>
            <dt>预约人</dt><dd>{{ o.预约人 || '—' }}</dd>
            <dt>现场核验时间</dt><dd>{{ o.现场核验时间 || '未回传' }}</dd>
            <dt>核验凭据</dt><dd class="mono">{{ o.核验凭据编号 || '—' }}</dd>
            <dt>核验人 / 说明</dt><dd>{{ [o.核验人, o.核验说明].filter(Boolean).join('；') || '—' }}</dd>
            <dt>确认 / 交接时间</dt><dd>{{ o.确认时间 || o.交接时间 || '—' }}</dd>
            <dt>备注</dt><dd>{{ o.备注说明 || '—' }}</dd>
          </dl>

          <!-- 现场凭据录入表单 -->
          <form v-if="verifyFormId === o.id" class="verify-form" :data-testid="`verify-form-${o.id}`"
                @submit.prevent="submitVerify(o)">
            <label><span>完成凭据编号</span>
              <input v-model="verifyDraft.credential" :data-testid="`verify-credential-${o.id}`"
                     :placeholder="`留空则自动生成 XC-${deviceId}-${o.id}-日期`" />
            </label>
            <label><span>核验人</span>
              <input v-model="verifyDraft.verifier" :data-testid="`verify-verifier-${o.id}`" placeholder="现场核验人/组" />
            </label>
            <label class="full"><span>现场核验说明（照片/耳标/签字等凭据）</span>
              <input v-model="verifyDraft.evidence" :data-testid="`verify-evidence-${o.id}`"
                     placeholder="如：现场照片3张+耳标核对+双方签字" />
            </label>
            <div class="page-actions">
              <button class="btn" type="button" @click="verifyFormId = null">取消</button>
              <button class="btn primary" type="submit" :data-testid="`submit-verify-${o.id}`"
                      :disabled="pendingKey === `verify-${o.id}`">提交现场核验凭据</button>
            </div>
          </form>

          <!-- 冲突回执内联 -->
          <div v-if="conflictForId === o.id && conflictMessage" class="inline-conflict"
               :data-testid="`conflict-inline-${o.id}`">
            <p>{{ conflictMessage }}</p>
            <button class="btn primary" type="button" :data-testid="`conflict-handover-${o.id}`"
                    @click="handoverOrder(o)">仍要办理实地交接（保留旧部署）</button>
            <button class="btn" type="button" @click="conflictForId = null">知道了</button>
          </div>
        </article>
        <p v-if="!bundle.pickup_orders.length" class="empty-state">暂无接机单。</p>

        <!-- 新预约单 -->
        <form class="pickup-form" data-testid="new-pickup-form" @submit.prevent="submitPickup">
          <h4>登记新的接机预约单（新部署须本次实选物种档案和个体）</h4>
          <div class="form-grid">
            <label><span>接领组别</span>
              <input v-model="newPickup.group" data-testid="pickup-group" list="group-options"
                     placeholder="如 羊组 / 藏羚羊组" required />
            </label>
            <datalist id="group-options">
              <option value="羊组"></option>
              <option value="藏羚羊组"></option>
            </datalist>
            <label><span>本次实选物种档案</span>
              <select v-model="newPickup.speciesId" data-testid="pickup-species" required>
                <option value="">请选择物种档案</option>
                <option v-for="s in speciesOptions" :key="String(s.id)" :value="String(s.id)">
                  {{ s['物种名称'] }}（{{ s.status }}）
                </option>
              </select>
            </label>
            <label><span>目标个体 / 实际佩戴对象</span>
              <input v-model="newPickup.individual" data-testid="pickup-individual"
                     placeholder="如 羊#YQ-021" required />
            </label>
            <label><span>预约时间</span>
              <input v-model="newPickup.time" data-testid="pickup-time" placeholder="2026-12-01 08:30" />
            </label>
            <label class="full"><span>备注</span>
              <input v-model="newPickup.remark" data-testid="pickup-remark" placeholder="预约单号/现场安排等" />
            </label>
          </div>
          <div class="page-actions">
            <button class="btn primary" type="submit" data-testid="submit-pickup"
                    :disabled="pendingKey === 'create-pickup'">登记预约单</button>
          </div>
        </form>
      </section>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import {
  cancelPickupOrder,
  confirmDeployment,
  getDeviceDetail,
  handoverDevice,
  listEntries,
  runAction,
  verifyPickupOrder,
  createPickupOrder,
} from '@/api/backend-service'
import type {
  DeploymentRecord,
  DeviceDetailBundle,
  EntryRow,
  GroupView,
  PickupOrder,
} from '@/data/types'

const route = useRoute()
const deviceId = computed(() => Number(String(route.params.deviceId ?? '0')))

const bundle = ref<DeviceDetailBundle | null>(null)
const speciesOptions = ref<EntryRow[]>([])
const loading = ref(false)
const loadError = ref('')
const notice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
const pendingKey = ref('')

const verifyFormId = ref<number | null>(null)
const verifyDraft = ref({ credential: '', verifier: '', evidence: '' })
const cancelArmed = ref<number | null>(null)
const conflictForId = ref<number | null>(null)
const conflictMessage = ref('')
const newPickup = ref({ group: '', speciesId: '', individual: '', time: '', remark: '' })

const deviceInfoFields = ['设备编号', '设备类型', '佩戴对象', '物种名称', '个体编号', '信号频率', '电池续航', '部署日期', '负责人', '备注说明']

const unsyncedVerified = computed<PickupOrder[]>(() => {
  if (!bundle.value) return []
  const activeNo = bundle.value.active_deployment?.关联接机单号
  return bundle.value.pickup_orders.filter(
    (o) => o.单据状态 === '现场已核验' && o.接机单号 !== activeNo,
  )
})

function display(value: unknown): string {
  if (value === undefined || value === null || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.map((v) => String(v)).join('、') : '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function rangeText(d: DeploymentRecord): string {
  const start = d.生效开始 || ''
  const end = d.生效结束 || ''
  if (start && end) return `${start} 至 ${end}`
  if (start) return `${start} 至今`
  return '生效范围未登记'
}

function depStatusClass(status: string): string {
  if (status === '活动') return 'dep-active'
  if (status === '已交接') return 'dep-handover'
  return 'dep-recycled'
}

function orderStatusClass(state: string): string {
  if (state === '已确认部署') return 'order-confirmed'
  if (state === '现场已核验') return 'order-verified'
  if (state === '未执行') return 'order-canceled'
  if (state === '已交接') return 'order-handover'
  return 'order-appointed'
}

async function loadDetail() {
  loading.value = true
  loadError.value = ''
  try {
    bundle.value = await getDeviceDetail(deviceId.value)
  } catch (error) {
    bundle.value = null
    loadError.value = error instanceof Error ? error.message : '设备详情读取失败'
  } finally {
    loading.value = false
  }
}

async function loadSpecies() {
  try {
    const page = await listEntries('species_register')
    speciesOptions.value = page.items
  } catch {
    speciesOptions.value = []
  }
}

function flash(kind: 'ok' | 'err', text: string) {
  notice.value = { kind, text }
}

function findOrderByGroup(g: GroupView): PickupOrder | undefined {
  return bundle.value?.pickup_orders.find(
    (o) => o.接机单号 === g.order_no || (o.接领组别 === g.group && o.单据状态 === g.order_state),
  )
}

function toggleVerifyForm(o: PickupOrder) {
  if (verifyFormId.value === o.id) {
    verifyFormId.value = null
    return
  }
  verifyFormId.value = o.id
  verifyDraft.value = { credential: '', verifier: '', evidence: '' }
}

function armCancel(o: PickupOrder) {
  cancelArmed.value = o.id
}

async function submitVerify(o: PickupOrder) {
  pendingKey.value = `verify-${o.id}`
  try {
    const result = await verifyPickupOrder(deviceId.value, o.id, {
      核验凭据编号: verifyDraft.value.credential.trim(),
      核验人: verifyDraft.value.verifier.trim(),
      核验说明: verifyDraft.value.evidence.trim(),
    })
    if (!result.ok) {
      flash('err', result.message)
      return
    }
    flash('ok', result.message)
    verifyFormId.value = null
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '核验提交失败')
  } finally {
    pendingKey.value = ''
  }
}

async function doCancel(o: PickupOrder) {
  pendingKey.value = `cancel-${o.id}`
  try {
    const result = await cancelPickupOrder(deviceId.value, o.id, {
      reason: '现场确认预约最终未执行（值班员核销）',
    })
    if (!result.ok) {
      flash('err', result.message)
      return
    }
    flash('ok', result.message)
    cancelArmed.value = null
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '核销失败')
  } finally {
    pendingKey.value = ''
  }
}

async function confirmOrder(o: PickupOrder) {
  pendingKey.value = `confirm-${o.id}`
  conflictForId.value = null
  conflictMessage.value = ''
  try {
    const result = await confirmDeployment(deviceId.value, { order_id: o.id })
    if (!result.ok) {
      flash('err', result.message)
      if (result.code === 'DEPLOYMENT_CONFLICT') {
        conflictForId.value = o.id
        conflictMessage.value = result.message
      }
      return
    }
    flash('ok', result.message)
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '确认部署失败')
  } finally {
    pendingKey.value = ''
  }
}

async function handoverOrder(o: PickupOrder) {
  pendingKey.value = `handover-${o.id}`
  conflictForId.value = null
  conflictMessage.value = ''
  try {
    const result = await handoverDevice(deviceId.value, {
      order_id: o.id,
      note: `现场办理实地交接：${o.接领组别}凭核验凭据${o.核验凭据编号 || ''}取得设备`,
    })
    if (!result.ok) {
      flash('err', result.message)
      return
    }
    flash('ok', result.message)
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '实地交接失败')
  } finally {
    pendingKey.value = ''
  }
}

async function submitPickup() {
  if (!newPickup.value.group.trim() || !newPickup.value.speciesId || !newPickup.value.individual.trim()) {
    flash('err', '请填写接领组别、选择本次实选物种档案并填写目标个体/佩戴对象')
    return
  }
  pendingKey.value = 'create-pickup'
  try {
    const result = await createPickupOrder(deviceId.value, {
      接领组别: newPickup.value.group.trim(),
      species_id: Number(newPickup.value.speciesId),
      目标个体: newPickup.value.individual.trim(),
      预约时间: newPickup.value.time.trim(),
      备注说明: newPickup.value.remark.trim(),
    })
    if (!result.ok) {
      flash('err', result.message)
      return
    }
    flash('ok', result.message)
    newPickup.value = { group: '', speciesId: '', individual: '', time: '', remark: '' }
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '预约登记失败')
  } finally {
    pendingKey.value = ''
  }
}

async function genericDeviceAction(action: string) {
  pendingKey.value = `generic-${action}`
  try {
    const result = await runAction('tracking_device', deviceId.value, action)
    flash(result.ok ? 'ok' : 'err', result.message)
    await loadDetail()
  } catch (error) {
    flash('err', error instanceof Error ? error.message : '设备动作失败')
  } finally {
    pendingKey.value = ''
  }
}

function scrollToOrder(order: PickupOrder) {
  document
    .querySelector(`[data-testid="pickup-row-${order.id}"]`)
    ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function onProcedure(g: GroupView, key: string) {
  const order = findOrderByGroup(g)
  if (key === 'verify' && order) {
    toggleVerifyForm(order)
    scrollToOrder(order)
    return
  }
  if (key === 'cancel' && order) {
    armCancel(order)
    scrollToOrder(order)
    return
  }
  if (key === 'confirm' && order) {
    void confirmOrder(order)
    scrollToOrder(order)
    return
  }
  if (key === 'handover' && order) {
    void handoverOrder(order)
    scrollToOrder(order)
    return
  }
  if (key === 'mark_normal') {
    void genericDeviceAction('标记正常')
    return
  }
  if (key === 'recycle') {
    void genericDeviceAction('回收设备')
    return
  }
  if (key === 'rebook') {
    newPickup.value.group = g.group
    const species = speciesOptions.value.find((s) => String(s['物种名称']) === g.species_name)
    if (species) newPickup.value.speciesId = String(species.id)
    document.querySelector('[data-testid="new-pickup-form"]')?.scrollIntoView({ behavior: 'smooth' })
    return
  }
  if (key === 'view_history') {
    document.querySelector('[data-testid="deployment-history"]')?.scrollIntoView({ behavior: 'smooth' })
  }
}

onMounted(() => {
  void loadSpecies()
  void loadDetail()
})

watch(deviceId, () => {
  notice.value = null
  verifyFormId.value = null
  cancelArmed.value = null
  conflictForId.value = null
  void loadDetail()
})
</script>

<style scoped>
.device-detail { display: flex; flex-direction: column; gap: 16px; }
.dd-crumb a { color: #175849; font-size: 13px; text-decoration: none; }
.dd-crumb a:hover { text-decoration: underline; }
.dd-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.dd-head h2 { margin: 0; font-size: 26px; }
.dd-desc { color: #50665e; font-size: 13px; margin: 6px 0 0; max-width: 760px; line-height: 1.7; }
.dd-head-actions { display: flex; gap: 8px; }
.dd-message { border-radius: 8px; padding: 10px 14px; font-size: 13px; margin: 0; line-height: 1.6; }
.msg-ok { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
.msg-err { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
.dd-card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 18px; }
.dd-card h3 { margin: 0 0 14px; font-size: 17px; color: #163e32; }
.dd-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 18px; margin: 0; }
.dd-field dt { font-size: 12px; color: var(--muted); margin-bottom: 2px; }
.dd-field dd { margin: 0; font-size: 13px; line-height: 1.6; word-break: break-all; }
.device-quick-actions { display: flex; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
.action-warn-btn { color: #b42318; border-color: #f0c9c4; }
.conflict-card { border-color: #f0c9c4; background: #fffafa; }
.conflict-card h3 { color: #991b1b; }
.conflict-card p { font-size: 13px; line-height: 1.8; color: #7f1d1d; margin: 0 0 12px; }
.group-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }
.group-card { border: 1px solid var(--border); border-radius: 10px; padding: 14px; background: #fbfdfb; display: flex; flex-direction: column; gap: 10px; }
.group-winner { border-color: #708c70; box-shadow: 0 0 0 2px rgb(112 140 112 / 18%); background: #f4f9f1; }
.group-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.group-name { font-size: 16px; color: #163e32; }
.winner-badge { font-size: 12px; color: #64748b; background: #eef2f0; border-radius: 999px; padding: 3px 10px; }
.winner-badge.on { background: #dcfce7; color: #166534; font-weight: 700; }
.group-dl, .pickup-dl { display: grid; grid-template-columns: 7.5em 1fr; gap: 4px 10px; margin: 0; font-size: 13px; }
.group-dl dt, .pickup-dl dt { color: var(--muted); }
.group-dl dd, .pickup-dl dd { margin: 0; line-height: 1.6; word-break: break-all; }
.group-actions, .pickup-buttons { display: flex; flex-wrap: wrap; gap: 8px; }
.btn.small { min-height: 32px; padding: 4px 10px; font-size: 12px; }
.mono { font-family: "IBM Plex Mono", ui-monospace, monospace; font-size: 12.5px; }
.strong { font-weight: 700; }
.sub { display: block; color: var(--muted); font-size: 11.5px; }
.nowrap { white-space: nowrap; }
.dep-active { background: #dcfce7; color: #166534; }
.dep-handover { background: #fef3c7; color: #92400e; }
.dep-recycled { background: #e5e7eb; color: #374151; }
.order-appointed { background: #fef3c7; color: #92400e; }
.order-verified { background: #ffedd5; color: #9a3412; }
.order-confirmed { background: #dcfce7; color: #166534; }
.order-handover { background: #e0e7ff; color: #3730a3; }
.order-canceled { background: #fee2e2; color: #991b1b; }
.pickup-card { border: 1px solid var(--border); border-radius: 10px; padding: 14px; margin-bottom: 14px; background: #fcfdfc; }
.pickup-card[data-state="现场已核验"] { border-color: #fdba74; background: #fffdf9; }
.pickup-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.pickup-head > div:first-child { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.pickup-group { font-weight: 700; color: #175849; }
.cancel-confirm { font-size: 12px; color: #991b1b; align-self: center; }
.verify-form, .pickup-form { margin-top: 12px; border-top: 1px dashed var(--border); padding-top: 12px; }
.verify-form { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; }
.verify-form label, .form-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.verify-form .full { grid-column: 1 / -1; }
.verify-form input, .pickup-form input, .pickup-form select {
  font: inherit; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; color: #192e27; background: #fff;
}
.verify-form .page-actions { grid-column: 1 / -1; justify-content: flex-end; }
.pickup-form h4 { margin: 0 0 12px; font-size: 15px; color: #163e32; }
.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
.form-grid .full { grid-column: 1 / -1; }
.pickup-form .page-actions { margin-top: 12px; justify-content: flex-end; }
.inline-conflict { margin-top: 12px; border: 1px solid #fecaca; background: #fef2f2; border-radius: 8px; padding: 12px; }
.inline-conflict p { margin: 0 0 10px; font-size: 13px; color: #7f1d1d; line-height: 1.7; }
.inline-conflict .btn { margin-right: 8px; margin-bottom: 6px; }
@media (max-width: 720px) {
  .dd-card { padding: 14px; }
  .group-dl, .pickup-dl { grid-template-columns: 6.5em 1fr; }
}
</style>
