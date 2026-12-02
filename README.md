# 野生动物追踪与研究系统

生态学家、野外考察队员和数据分析师共同追踪野生动物活动轨迹，记录行为观测数据，分析种群迁徙规律后按研究周期汇总报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 物种登记 | `species_register` | 物种档案 | 物种名称、保护等级、分布区域 |
| 追踪设备 | `tracking_device` | 设备档案 | 设备编号、设备类型、佩戴对象 |
| 位置记录 | `location_record` | 位置数据 | 设备编号、经纬度、海拔高度 |
| 行为观测 | `behavior_observe` | 观测记录 | 观测对象、行为类型、起止时间 |
| 栖息地调查 | `habitat_survey` | 调查数据 | 调查区域、植被类型、水源距离 |
| 种群普查 | `population_census` | 普查记录 | 普查区域、目标物种、调查方法 |
| 迁徙路线 | `migration_track` | 迁徙路径 | 追踪个体、起点区域、途经区域 |
| 救护记录 | `rescue_record` | 救护档案 | 救护对象、发现地点、伤病情況 |
| 遗传样本 | `genetic_sample` | 样本档案 | 样本编号、来源个体、样本类型 |
| 巡护记录 | `patrol_record` | 巡护日志 | 巡护路线、巡护人员、发现情况 |
| 影像档案 | `photo_archive` | 影像记录 | 拍摄对象、拍摄地点、影像类型 |
| 研究成果 | `research_output` | 研究产出 | 成果标题、研究主题、作者团队 |
| 威胁评估 | `threat_assessment` | 评估报告 | 评估对象、威胁类别、威胁程度 |
| 装备管理 | `equipment_mgmt` | 装备档案 | 装备名称、装备类型、购入日期 |
| 公众宣教 | `public_education` | 宣教资料 | 资料名称、宣教主题、目标受众 |
| 合作项目 | `cooperation_project` | 项目档案 | 项目名称、合作机构、项目周期 |
| 数据分析 | `data_analysis` | 分析记录 | 分析主题、数据来源、分析方法 |
| 年度总结 | `annual_summary` | 总结报告 | 报告年份、覆盖物种、主要发现 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 部署归属核对与接机交接（羊 / 藏羚羊冲突修复）

旧实现给物种存档时用 `物种名称 in 佩戴对象` 做子串匹配，导致物种「羊」被佩戴对象
「藏羚羊#A034」里的名称片段错误拦截。修复后的归属核对见
`backend/app/services/attribution.py`：

- 只按**物种档案精确核对**：结构化 `物种档案ID` → 精确物种名 → 旧佩戴对象首段
  （`藏羚羊#A034` 取 `藏羚羊`，纯物种名原样命中）→ 显式 `归约物种:` 标注。
  「羊」永远不会命中「藏羚羊」，名称相近的不同物种互不阻塞。
- 物种「存档记录」的阻塞证据 `blockers` 随动作回执返回，分四类：
  `active_device`（同物种活跃设备）、`active_deployment`（台账活动部署）、
  `field_verification`（现场已完成核验但未同步的在途挂接）、
  `confirmed_pending_ledger`（已确认待入账）。只有「已预约」无凭据、
  预约「未执行」、部署已回收/已交接都不阻塞。
- 拦截回执在前端渲染为阻塞卡片，按钮可直接打开实际拦住记录的设备详情页
  （路由 `/tracking_device/{id}`，`DeviceDetailView.vue`）。

设备部署交接闭环（`backend/app/services/deployment.py`，路由
`backend/app/routers/deployment.py`）：

| 接口 | 作用 |
| --- | --- |
| `GET /api/tracking_device/{id}/detail` | 设备 + 部署履历 + 接机单 + 两组核对视图 |
| `POST /api/tracking_device/{id}/pickups` | 登记接机预约单（必须实选物种档案与个体） |
| `POST /api/tracking_device/{id}/pickups/{oid}/verify` | 登记现场完成凭据（预约→现场已核验） |
| `POST /api/tracking_device/{id}/pickups/{oid}/cancel` | 确认预约最终未执行并核销 |
| `POST /api/tracking_device/{id}/deployments` | 补录部署台账（旧部署留痕） |
| `POST /api/tracking_device/{id}/deployments/confirm` | 确认活动部署；已有异组活动部署时返回 `DEPLOYMENT_CONFLICT` |
| `POST /api/tracking_device/{id}/handover` | 实地交接：旧部署置「已交接」并新开独立编号部署 |

硬规则：已存档物种不能再把新部署确认成活动；同一设备不能同时向两个已核现场组
确认部署，必须显式交接；每次部署保留独立的「部署编号 / 生效范围 / 实际佩戴对象」，
新归属不覆盖旧部署。统一动作接口也支持别名动作
（`现场核验`、`确认接领`、`实地交接`、`确认预约未执行`，放在请求体 `values` 里）。

复现任务叙述的冲突现场（羊物种 + `GPS-YANG-009` 旧羊部署已回收 + 羊组带现场凭据
的在途预约 + 藏羚羊组工作台确认 D2）：

```bash
cd backend
.venv/bin/python scripts/seed_incident.py --variant credential    # 羊组有现场完成凭据（默认，存档被拦）
.venv/bin/python scripts/seed_incident.py --variant appointment   # 羊组只有预约单（存档可成功）
```

脚本幂等（设备已存在则跳过）；可用 `WORKBENCH_DB` 指向临时库做隔离演示，
也可用 `make incident` 运行默认凭据变体。

两种数据变体（羊组有现场完成凭据 / 羊组只有预约）的端到端验收脚本：

```bash
/workspace/backend/.venv/bin/python /workspace/selfcheck/verify_workflow.py
```

脚本会在临时库上启动三组隔离服务，覆盖存档拦截与回执、冲突、实地交接、回收、
存档成功、已存档物种禁新部署、台账保留与通用动作别名，共 65 项断言。

