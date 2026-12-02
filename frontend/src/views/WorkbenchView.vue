<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <select v-model="currentRole" class="role-select">
          <option value="">全部角色</option>
          <option v-for="r in availableRoles" :key="r" :value="r">{{ r }}</option>
        </select>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate" :disabled="!canCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows" :disabled="rows.length === 0">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <!-- 数据链路导航 -->
    <div v-if="crossRefs.length" class="link-nav">
      <span class="link-nav-label">数据链路：</span>
      <template v-for="(ref, i) in crossRefs" :key="ref.module">
        <span v-if="i > 0" class="link-arrow">→</span>
        <a :href="`#/${ref.module}`" class="link-tag">{{ ref.label }}</a>
      </template>
    </div>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item" :class="{ 'legend-active': item.count > 0 }">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <label class="filter-item">
        <span>状态筛选</span>
        <select v-model="filters.status" data-testid="filter-status">
          <option value="">全部状态</option>
          <option v-for="s in meta.statuses" :key="s" :value="s">{{ s }}</option>
        </select>
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>跨模块引用</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`"
            :data-status="String(row.status)" :class="{ 'row-abnormal': row.abnormal, 'row-pending': row.pending }">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>
            <span class="status-badge" :class="`status-${String(row.status).replace(/\s/g,'-')}`">
              {{ row.status }}
            </span>
          </td>
          <td class="cross-refs">
            <span v-if="getRowRefs(row).length" class="ref-count" @click="toggleRowRefs(row)">
              {{ getRowRefs(row).length }}个关联
            </span>
            <span v-else class="no-ref">—</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in getAvailableActions(row)"
              :key="action"
              class="link"
              :class="{ 'action-warn': isWarnAction(action), 'action-disabled': isActionDisabled(action, row) }"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              :disabled="isActionDisabled(action, row)"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.key === 'tracking_device'"
              class="link detail-link"
              type="button"
              :data-testid="`device-detail-${row.id}`"
              @click="openDeviceDetail(row)"
            >
              部署详情/交接
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 登记表单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}
            <template v-if="createWarnings[field]">
              <span class="field-warn">{{ createWarnings[field] }}</span>
            </template>
          </span>
          <input
            v-model="createValues[field]"
            :data-testid="`create-${field}`"
            :required="meta.fields.slice(0, 3).includes(field)"
            @input="onFieldChange(field)"
          />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 动作拦截回执：结构化列出实际拦住记录的同物种设备，可直接打开设备详情 -->
    <div v-if="receipt" class="modal-backdrop receipt-backdrop" data-testid="blocking-receipt">
      <div class="modal receipt-modal" role="dialog" aria-label="拦截回执">
        <h3 class="receipt-title">⚠ 操作被拦截 · 阻塞回执</h3>
        <p class="receipt-message" data-testid="receipt-message">{{ receipt.message }}</p>
        <ul class="blocker-list">
          <li
            v-for="(blocker, index) in receipt.blockers"
            :key="`${blocker.kind}-${blocker.device_id}-${index}`"
            class="blocker-card"
            :data-testid="`blocker-${blocker.device_id ?? index}`"
          >
            <div class="blocker-head">
              <span class="blocker-kind">{{ blocker.kind_label || blocker.kind }}</span>
              <strong class="blocker-code">{{ blocker.device_code || `设备#${blocker.device_id}` }}</strong>
              <span v-if="blocker.device_status" class="status-badge"
                    :class="`status-${String(blocker.device_status).replace(/\s/g,'-')}`">
                {{ blocker.device_status }}
              </span>
            </div>
            <p class="blocker-reason">{{ blocker.reason }}</p>
            <div v-if="blocker.order_no || blocker.deployment_no || blocker.credential_no" class="blocker-meta">
              <span v-if="blocker.order_no">接机单：{{ blocker.order_no }}</span>
              <span v-if="blocker.group">组别：{{ blocker.group }}</span>
              <span v-if="blocker.credential_no">现场凭据：{{ blocker.credential_no }}</span>
              <span v-if="blocker.deployment_no">部署编号：{{ blocker.deployment_no }}</span>
            </div>
            <button
              v-if="blocker.device_id"
              class="btn primary blocker-open"
              type="button"
              :data-testid="`open-blocker-${blocker.device_id}`"
              @click="openBlockerDevice(blocker)"
            >
              打开实际拦住它的设备（{{ blocker.device_code }}）
            </button>
          </li>
        </ul>
        <div class="page-actions receipt-actions">
          <button class="btn" type="button" data-testid="dismiss-receipt" @click="dismissReceipt">关闭回执</button>
          <button class="btn primary" type="button" @click="dismissReceipt()">我已核对，重新提交</button>
        </div>
        <p class="receipt-hint">提示：处置设备部署/接机核验后，回到本页再次执行同一动作即可重新核对。</p>
      </div>
    </div>

    <!-- 跨模块引用详情面板 -->
    <div v-if="expandedRow" class="ref-panel">
      <h4>{{ meta.entity }} {{ expandedRow.id }} 的跨模块关联</h4>
      <div v-if="getRowRefs(expandedRow).length" class="ref-grid">
        <div v-for="ref in getRowRefs(expandedRow)" :key="ref.module + ref.id" class="ref-card">
          <span class="ref-module">{{ ref.module }}</span>
          <span>#{{ ref.id }}</span>
          <span class="ref-status">{{ ref.status }}</span>
        </div>
      </div>
      <p v-else class="empty-state">暂无跨模块关联</p>
      <button class="btn" @click="expandedRow = null">关闭</button>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

import { availableRoles, useWorkbench } from '@/composables/useWorkbench'
import type { BlockingReceiptItem, EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const router = useRouter()
const {
  meta, rows, total, errorMessage, filters, filterFields, showCreate, creating,
  createValues, createWarnings, expandedRow, currentRole, canCreate, crossRefs,
  stats, statusSummary, receipt, dismissReceipt, getRowRefs, toggleRowRefs, getAvailableActions,
  isWarnAction, isActionDisabled, onFieldChange, resetFilters, exportRows,
  openCreate, submitCreate, runAction, reload,
} = useWorkbench(() => props.moduleKey)

function openDeviceDetail(row: EntryRow) {
  void router.push(`/tracking_device/${Number(row.id)}`)
}

function openBlockerDevice(blocker: BlockingReceiptItem) {
  const path = blocker.open_path || (blocker.device_id ? `/tracking_device/${blocker.device_id}` : '')
  dismissReceipt()
  if (path) void router.push(path)
}
</script>

<style scoped>
.link-nav {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 8px 0 12px;
  font-size: 13px;
}
.link-nav-label { color: #50665e; }
.link-arrow { color: #94a3b8; }
.link-tag {
  background: #e6ede7;
  padding: 2px 8px;
  border-radius: 4px;
  color: #175849;
  text-decoration: none;
  font-size: 12px;
}
.link-tag:hover { background: #dce9cc; }
.role-select {
  padding: 6px 10px;
  border: 1px solid #9eafa4;
  border-radius: 6px;
  font-size: 13px;
}
.status-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 10px;
  font-size: 12px;
  font-weight: 500;
}
.status-badge.status-已入库, .status-badge.status-信号正常, .status-badge.status-已归档,
.status-badge.status-已审核, .status-badge.status-已报到, .status-badge.status-已确认,
.status-badge.status-已康复, .status-badge.status-已放归, .status-badge.status-已发表,
.status-badge.status-已引用, .status-badge.status-已签发, .status-badge.status-已发布 {
  background: #dcfce7; color: #166534;
}
.status-badge.status-待登记, .status-badge.status-待部署, .status-badge.status-待调查,
.status-badge.status-待普查, .status-badge.status-待救护, .status-badge.status-待采集,
.status-badge.status-待填写, .status-badge.status-待整理, .status-badge.status-待评估,
.status-badge.status-待更新, .status-badge.status-待补充, .status-badge.status-待标注,
.status-badge.status-待复核, .status-badge.status-待分析, .status-badge.status-待立项,
.status-badge.status-待绘制 {
  background: #fef3c7; color: #92400e;
}
.status-badge.status-异常数据, .status-badge.status-需复查, .status-badge.status-需重查,
.status-badge.status-需跟进, .status-badge.status-需更新, .status-badge.status-待维修,
.status-badge.status-待更新 {
  background: #fee2e2; color: #991b1b;
}
.row-abnormal { background: #fff5f5; }
.row-pending { background: #fffbeb; }
.cross-refs { min-width: 6em; }
.ref-count {
  color: #1f6feb;
  cursor: pointer;
  font-size: 12px;
  border-bottom: 1px dashed #1f6feb;
}
.no-ref { color: #94a3b8; }
.ref-panel {
  margin: 12px 0;
  padding: 16px;
  background: #fff;
  border: 1px solid #d8dee6;
  border-radius: 8px;
}
.ref-panel h4 { margin: 0 0 10px; }
.ref-grid { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.ref-card {
  padding: 6px 10px;
  background: #f1f5f9;
  border-radius: 6px;
  font-size: 12px;
  display: flex;
  gap: 8px;
}
.ref-module { font-weight: 600; color: #175849; }
.ref-status { color: #94a3b8; }
.action-warn { color: #b42318 !important; }
.action-disabled { opacity: 0.4; cursor: not-allowed; }
.field-warn { color: #b45309; font-weight: normal; }
.legend-item { margin-right: 12px; color: #94a3b8; font-size: 12px; }
.legend-active { color: #1f2937; font-weight: 500; }
.detail-link { font-weight: 600; color: #175849; }
.receipt-backdrop { z-index: 40; }
.receipt-modal { width: min(720px, 100%); border-top: 4px solid #b42318; }
.receipt-title { margin: 0 0 8px; color: #991b1b; font-size: 18px; }
.receipt-message {
  background: #fef2f2; border: 1px solid #fecaca; color: #7f1d1d;
  border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.7; margin: 0 0 14px;
}
.blocker-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 12px; }
.blocker-card {
  border: 1px solid #f0c9c4; background: #fffafa; border-radius: 10px; padding: 12px 14px;
}
.blocker-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }
.blocker-kind {
  background: #fee2e2; color: #991b1b; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600;
}
.blocker-code { font-size: 15px; color: #192e27; }
.blocker-reason { margin: 4px 0 8px; font-size: 13px; line-height: 1.7; color: #374151; }
.blocker-meta { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: 12px; color: #50665e; margin-bottom: 10px; }
.blocker-open { min-height: 36px; padding: 6px 14px; font-size: 13px; }
.receipt-actions { margin-top: 16px; justify-content: flex-end; }
.receipt-hint { margin: 10px 0 0; font-size: 12px; color: #64748b; }
</style>