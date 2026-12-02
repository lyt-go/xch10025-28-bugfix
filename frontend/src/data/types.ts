// 工作台的记录、分页结果与操作回执。

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean | undefined | unknown
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
  /** 存在专属详情页时的路由前缀，例如追踪设备详情 `/tracking_device`。 */
  detailRoute?: string
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

/** 存档/动作拦截回执中的结构化阻塞证据。 */
export type BlockingReceiptItem = {
  kind: string
  kind_label?: string
  reason: string
  module?: string
  device_id?: number
  device_code?: string
  device_status?: string
  wearing_object?: string
  open_path?: string
  order_pk?: number
  order_id?: string
  order_no?: string
  group?: string
  credential_no?: string
  verified_at?: string
  deployment_id?: number
  deployment_no?: string
  effective_range?: string
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: EntryRow | null
  blockers?: BlockingReceiptItem[]
  data?: Record<string, unknown>
  code?: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 设备部署台账中的一次独立部署。 */
export type DeploymentRecord = {
  id: number
  部署编号: string
  设备编号: string
  物种档案ID?: number | string
  物种名称: string
  个体编号?: string
  实际佩戴对象: string
  接领组别: string
  来源?: string
  关联order_id?: number | string | null
  关联接机单号?: string
  凭据编号?: string
  生效开始?: string
  生效结束?: string
  状态: string
  经办人?: string
  交接说明?: string
  结束时间?: string
  记录时间?: string
  [key: string]: unknown
}

/** 设备上的接机/接领核验单。 */
export type PickupOrder = {
  id: number
  接机单号: string
  设备编号: string
  接领组别: string
  目标物种: string
  物种档案ID?: number | string
  目标个体?: string
  预约时间?: string
  预约人?: string
  单据状态: string
  现场核验时间?: string
  核验凭据编号?: string
  核验人?: string
  核验说明?: string
  确认时间?: string
  交接时间?: string
  备注说明?: string
  创建时间?: string
  [key: string]: unknown
}

export type GroupProcedure = { key: string; label: string }

export type GroupView = {
  group: string
  species_name: string
  order_no: string
  order_state: string
  credential_no: string
  verified: boolean
  actually_received: boolean
  current_deployment_no: string
  wearing_object: string
  next_actions: GroupProcedure[]
}

export type DeviceDetailBundle = {
  device: EntryRow & {
    deployments?: DeploymentRecord[]
    pickup_orders?: PickupOrder[]
  }
  deployments: DeploymentRecord[]
  pickup_orders: PickupOrder[]
  groups: GroupView[]
  active_deployment: DeploymentRecord | null
}

export type WorkflowActionResult = ActionResult & {
  order?: PickupOrder
  deployment?: DeploymentRecord
  closed_deployment?: DeploymentRecord | null
  conflict?: {
    current_deployment?: DeploymentRecord
    current_order?: PickupOrder | null
    requested_order?: PickupOrder | null
    device_id?: number
    open_path?: string
  } | null
}
