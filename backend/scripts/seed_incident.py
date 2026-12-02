"""构建任务叙述中的“羊 / 藏羚羊 同一台设备冲突现场”（幂等）。

现场初始状态（对应需求描述）：
  * 物种登记中有物种档案「羊」（已入库）；
  * 设备 GPS-YANG-009 原属羊组，D1 部署「DEP-GPS-YANG-009-D1」已办回收，
    编号/生效范围/实际佩戴对象保留在部署台账；
  * 本轮藏羚羊组从设备工作台确认另一张接领，D2 活动部署
    「DEP-GPS-YANG-009-D2」佩戴「藏羚羊#A091」，设备当前归属为藏羚羊；
  * 羊组持有效预约单「JJ-009-01」到现场接机，已完成现场核验并留有完成凭据
    「XC-YANG-20261201-01」，确认挂到羊群个体「羊#YQ-021」，
    但核验结果尚未传回追踪设备工作台（接单状态=现场已核验）。

此时在物种工作台给「羊」存档：
  * 旧的子串匹配会被藏羚羊设备（含“羊”字片段）错误拦截；
  * 修复后藏羚羊设备不拦羊存档，但羊组那张带现场凭据的在途挂接应拦截，
    回执可直接打开 GPS-YANG-009 设备详情。

用法（在 backend 目录下）：
    .venv/bin/python scripts/seed_incident.py                       # 凭据变体（默认）
    .venv/bin/python scripts/seed_incident.py --variant appointment  # 预约变体（羊组只有预约）
可用 WORKBENCH_DB 指向临时库做隔离演示。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.deployment import deployment_service  # noqa: E402
from app.services.species_register import SpeciesRegisterService  # noqa: E402
from app.services.tracking_device import TrackingDeviceService  # noqa: E402
from app.store import store  # noqa: E402

SHEEP_NAME = "羊"
DEVICE_CODE = "GPS-YANG-009"


def main() -> int:
    parser = argparse.ArgumentParser(description="构建羊/藏羚羊设备冲突现场")
    parser.add_argument(
        "--variant", choices=["credential", "appointment"], default="credential",
        help="credential=羊组有现场完成凭据（默认，存档应被拦截）；"
             "appointment=羊组只有预约单（存档可成功）",
    )
    args = parser.parse_args()
    appointment_only = args.variant == "appointment"

    sheep = next(
        (r for r in store.rows("species_register") if str(r.get("物种名称")) == SHEEP_NAME),
        None,
    )
    if sheep is None:
        sheep, missing = SpeciesRegisterService().create_entry(
            {
                "物种名称": SHEEP_NAME,
                "保护等级": "国家二级",
                "分布区域": "三江源周边高寒草场/可可西里东部",
                "种群数量": "约8000",
                "栖息地类型": "高寒草甸/裸岩",
                "登记人": "张凤龙",
                "登记日期": "2026-11-20",
                "备注说明": "羊组监测物种，与藏羚羊同域分布；部署归属核对以本物种档案为准",
            }
        )
        if missing:
            print(f"羊物种档案创建失败：{missing}")
            return 1
        SpeciesRegisterService().run_action(sheep["id"], "确认入库")
        sheep = store.find("species_register", sheep["id"])
        print(f"已创建物种档案「{SHEEP_NAME}」 id={sheep['id']} 状态={sheep['status']}")
    else:
        print(f"物种档案「{SHEEP_NAME}」已存在 id={sheep['id']} 状态={sheep['status']}")

    device = next(
        (d for d in store.rows("tracking_device") if str(d.get("设备编号")) == DEVICE_CODE),
        None,
    )
    if device is not None:
        print(f"冲突现场设备 {DEVICE_CODE} 已存在 id={device['id']}，跳过构建（幂等）。")
        print("如需重建，请删除 WORKBENCH_DB 指向的 sqlite 后重新运行。")
        return 0

    device, missing = TrackingDeviceService().create_entry(
        {
            "设备编号": DEVICE_CODE,
            "设备类型": "GPS卫星项圈",
            "佩戴对象": "藏羚羊#A091",
            "信号频率": "401.650MHz",
            "电池续航": "24个月",
            "部署日期": "2026-11-28",
            "负责人": "张凤龙",
            "备注说明": (
                "冲突现场设备：原属羊组（D1已回收），本轮藏羚羊组经设备工作台确认接领；"
                "归约物种:藏羚羊"
            ),
        }
    )
    if missing:
        print(f"设备创建失败：{missing}")
        return 1
    device_id = device["id"]
    print(f"已创建设备 {DEVICE_CODE} id={device_id}")

    # D1：原属羊的历史部署，已回收（独立编号/生效范围/实际佩戴对象）。
    r1 = deployment_service.record_deployment(
        device_id,
        {
            "deployment_no": f"DEP-{DEVICE_CODE}-D1",
            "species_id": sheep["id"],
            "individual": "YQ-021",
            "wearing_object": "羊#YQ-021",
            "group": "羊组",
            "effective_start": "2026-03-10",
            "effective_end": "2026-11-20",
            "状态": "已回收",
            "source": "历史部署（电池更换后回收）",
            "operator": "扎西",
            "note": "羊组2026春季批次佩戴个体YQ-021，设备回收检测后重新投入调度",
            "credential_no": "HS-YANG-20261120-01",
        },
    )
    print("D1:", r1["message"])

    # 羊组：有效预约单 → 现场完成核验（凭据留痕，结果未同步）。
    po_sheep = deployment_service.create_pickup(
        device_id,
        {
            "接机单号": f"JJ-{int(device_id):03d}-01",
            "接领组别": "羊组",
            "species_id": sheep["id"],
            "目标个体": "羊#YQ-021",
            "预约时间": "2026-12-01 08:30",
            "预约人": "羊组现场负责人 扎西",
            "备注说明": "有效预约单 YUYANG-20261201-07；计划在羊群越冬草场接机",
        },
    )
    sheep_order = po_sheep["order"]
    if appointment_only:
        print(
            f"羊组预约+（不核验）: 接机单「{sheep_order['接机单号']}」保持「已预约」，"
            f"无现场完成凭据（预约变体）"
        )
    else:
        v_sheep = deployment_service.verify_pickup(
            device_id,
            sheep_order["id"],
            {
                "核验凭据编号": "XC-YANG-20261201-01",
                "核验人": "羊组现场核验员 扎西/索南",
                "核验时间": "2026-12-01 11:20:00",
                "核验说明": "现场照片3张+耳标YQ-021核对+两组接机签字；设备已挂到羊群个体，确认结果待回传工作台",
            },
        )
        print("羊组预约+核验:", v_sheep["message"])

    # 藏羚羊组：另一张接领单 → 核验 → 从设备工作台确认部署（D2 活动，当前归属藏羚羊）。
    po_cla = deployment_service.create_pickup(
        device_id,
        {
            "接机单号": f"JJ-{int(device_id):03d}-02",
            "接领组别": "藏羚羊组",
            "species_id": 1,  # 种子数据中「藏羚羊」物种档案 id=1
            "目标个体": "藏羚羊#A091",
            "预约时间": "2026-11-28 10:00",
            "预约人": "张凤龙",
            "备注说明": "唐古拉山区域新个体A091接领",
        },
    )
    cla_order = po_cla["order"]
    deployment_service.verify_pickup(
        device_id,
        cla_order["id"],
        {
            "核验凭据编号": "XC-CLA-20261128-09",
            "核验人": "张凤龙",
            "核验时间": "2026-11-28 12:05:00",
            "核验说明": "卓乃湖迁徙通道现场核验，项圈信号正常",
        },
    )
    c_cla = deployment_service.confirm_deployment(
        device_id,
        {
            "order_id": cla_order["id"],
            "deployment_no": f"DEP-{DEVICE_CODE}-D2",
            "effective_start": "2026-11-28",
            "source": "设备工作台确认接领",
            "operator": "张凤龙",
        },
    )
    print("藏羚羊组工作台确认:", c_cla["message"])

    print("\n冲突现场构建完成：")
    print(f"  变体：{args.variant}")
    print(f"  羊物种档案 id={sheep['id']}（状态 {store.find('species_register', sheep['id'])['status']}）")
    print(f"  设备 {DEVICE_CODE} id={device_id}，当前佩戴对象={store.find('tracking_device', device_id)['佩戴对象']}")
    sheep_state = store.find("tracking_device", device_id)["pickup_orders"][0]["单据状态"]
    print(f"  羊组接单状态={sheep_state}")
    if appointment_only:
        print("此时对「羊」执行「存档记录」应成功（仅预约不构成同物种活跃设备；藏羚羊设备不拦羊）。")
    else:
        print("此时在物种登记工作台对「羊」执行「存档记录」应被羊组在途凭据拦截，回执可打开 GPS-YANG-009。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
