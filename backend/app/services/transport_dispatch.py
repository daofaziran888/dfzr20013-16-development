"""婚车调度 · 跨车批次换乘领域服务。

领域集合（均存放于通用 store，随跨集合事务一起提交或回滚）：
- transport_vehicle        车辆：座位/行李容量与车辆状态
- transport_ride           待乘记录：每位宾客一条活动记录，安排版本随换车递增
- transport_transfer_batch 跨车批次换乘单：幂等批次号 + 逐人换车回执
- transport_departure      出发记录：实际人员与实际时间，落单后不可变
- schedule_gate            排期闸口：按乘车分组的实际抵达前置条件控制环节放行

容量口径：状态为 待乘/已登车/已抵达 的记录占用当前车辆的座位与行李；
换车只改车辆归属并递增安排版本，宾客本身的登车状态保持不变；
已出发车辆的名单只读出不写入，未接到的记录不再占容量，但其备选安排可随时重算。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

VEHICLES = "transport_vehicle"
RIDES = "transport_ride"
BATCHES = "transport_transfer_batch"
DEPARTURES = "transport_departure"
GATES = "schedule_gate"

COLLECTIONS = [VEHICLES, RIDES, BATCHES, DEPARTURES, GATES]
OCCUPYING_STATUSES = {"待乘", "已登车", "已抵达"}
DEPARTED_VEHICLE_STATUSES = {"已出发", "已抵达"}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class TransportDispatchService:
    """婚车批次换乘与排期抵达闸口的全部领域判断都收敛在本服务内。"""

    # ------------------------------------------------------------------ 读取
    def list_vehicles(self) -> list[dict[str, Any]]:
        return [self.vehicle_snapshot(vehicle["id"]) for vehicle in store.rows(VEHICLES)]

    def vehicle_snapshot(self, vehicle_id: int) -> dict[str, Any]:
        vehicle = self._find(VEHICLES, vehicle_id)
        if vehicle is None:
            return {}
        occupying = [
            ride for ride in store.rows(RIDES)
            if ride["车辆id"] == vehicle_id and ride["状态"] in OCCUPYING_STATUSES
        ]
        seat_used = len(occupying)
        luggage_used = sum(int(ride["行李件数"]) for ride in occupying)
        return {
            **vehicle,
            "已占座位": seat_used,
            "空余座位": int(vehicle["座位容量"]) - seat_used,
            "已占行李": luggage_used,
            "空余行李": int(vehicle["行李容量"]) - luggage_used,
            "车上名单": [
                {"ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
                 "乘车分组": ride["乘车分组"], "状态": ride["状态"],
                 "行李件数": ride["行李件数"], "安排版本": ride["安排版本"]}
                for ride in occupying
            ],
            "待乘未到": [
                {"ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
                 "乘车分组": ride["乘车分组"], "行李件数": ride["行李件数"]}
                for ride in occupying if ride["状态"] == "待乘"
            ],
        }

    def list_rides(
        self, *, group: str | None = None, vehicle_id: int | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = store.rows(RIDES)
        if group:
            rows = [ride for ride in rows if ride["乘车分组"] == group]
        if vehicle_id is not None:
            rows = [ride for ride in rows if ride["车辆id"] == vehicle_id]
        if status:
            rows = [ride for ride in rows if ride["状态"] == status]
        return rows

    def list_batches(self) -> list[dict[str, Any]]:
        return store.rows(BATCHES)

    def get_batch(self, batch_no: str) -> dict[str, Any] | None:
        return next(
            (batch for batch in store.rows(BATCHES) if batch["批次号"] == batch_no), None
        )

    def list_departures(self) -> list[dict[str, Any]]:
        return store.rows(DEPARTURES)

    def list_gates(self) -> list[dict[str, Any]]:
        return [self.gate_snapshot(gate["id"]) for gate in store.rows(GATES)]

    def gate_snapshot(self, gate_id: int) -> dict[str, Any]:
        gate = self._find(GATES, gate_id)
        if gate is None:
            return {}
        rides = [ride for ride in store.rows(RIDES)
                 if ride["乘车分组"] == gate["乘车分组"]]
        missing = [ride for ride in rides if ride["状态"] != "已抵达"]
        return {
            **gate,
            "未到人员": [self._ride_arrow(ride) for ride in missing],
            "可放行": not missing,
            "暂停环节": gate.get("受控环节", []) if missing else [],
        }

    def next_arrangements(self, ride_id: int) -> dict[str, Any]:
        """未接到宾客的下一个有资格安排：按预计到达时间排序的可载车辆。"""
        ride = self._find(RIDES, ride_id)
        if ride is None:
            return {"ok": False, "message": f"待乘记录 {ride_id} 不存在"}
        options = []
        for vehicle in store.rows(VEHICLES):
            # 下一个安排必须是另一辆可载的车，本车（含刚错过的首发车）不再推荐。
            if vehicle["id"] == ride["车辆id"]:
                continue
            if vehicle["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
                continue
            snapshot = self.vehicle_snapshot(vehicle["id"])
            if snapshot["空余座位"] < 1:
                continue
            if snapshot["空余行李"] < int(ride["行李件数"]):
                continue
            if self._guest_elsewhere(ride["宾客姓名"], exclude_ride_id=ride["id"]):
                continue
            options.append({
                "车辆id": vehicle["id"], "登记编号": vehicle["登记编号"],
                "车辆型号": vehicle["车辆型号"], "司机安排": vehicle["司机安排"],
                "预计到达": vehicle["到达时间"],
                "空余座位": snapshot["空余座位"], "空余行李": snapshot["空余行李"],
            })
        options.sort(key=lambda item: (item["预计到达"], item["车辆id"]))
        return {
            "ok": True,
            "ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
            "当前状态": ride["状态"], "行李件数": ride["行李件数"],
            "下一个有资格的安排": options[0] if options else None,
            "全部候选": options,
        }

    def reassign_missing(self, ride_id: int, target_vehicle_id: int) -> dict[str, Any]:
        """未接到宾客补办：按备选资格重验后改派，沿用批次回执留痕。"""
        with store.edit_many(COLLECTIONS) as txn:
            ride = next((r for r in txn[RIDES] if r["id"] == ride_id), None)
            if ride is None:
                return {"ok": False, "message": f"待乘记录 {ride_id} 不存在"}
            if ride["状态"] != "未接到":
                return {"ok": False,
                        "message": f"宾客当前状态为「{ride['状态']}」，只有未接到者可补办改派"}
            target = next(
                (v for v in txn[VEHICLES] if v["id"] == target_vehicle_id), None
            )
            if target is None:
                return {"ok": False, "message": f"目标车辆 {target_vehicle_id} 不存在"}
            if target["id"] == ride["车辆id"]:
                return {"ok": False, "message": "改派目标必须不同于错过的车辆"}
            if target["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
                return {"ok": False,
                        "message": f"目标车辆 {target['登记编号']} 已出发，停止登车"}
            options = self._options_in(txn, ride)
            if not any(opt["车辆id"] == target_vehicle_id for opt in options):
                return {"ok": False,
                        "message": "目标车辆当前不满足座位/行李资格，无可执行的备选安排"}
            ride.setdefault("安排历史", []).append({
                "版本": ride["安排版本"], "车辆id": ride["车辆id"],
                "状态": ride["状态"], "时间": ride.get("未接到时间"),
                "去向": "未接到补办改派",
            })
            ride["车辆id"] = target_vehicle_id
            ride["安排版本"] = int(ride["安排版本"]) + 1
            ride["状态"] = "已登车"
            ride["登车时间"] = _now()
            ride.pop("备选安排", None)
            self._refresh_gates(txn, reason=f"未接到宾客 {ride['宾客姓名']} 补办改派")
            return {"ok": True, "message": f"{ride['宾客姓名']} 已改派至 {target['登记编号']}",
                    "ride": ride}

    # ---------------------------------------------------------- 发车就绪核查
    def departure_readiness(self, vehicle_id: int) -> dict[str, Any]:
        vehicle = self._find(VEHICLES, vehicle_id)
        if vehicle is None:
            return {"ok": False, "message": f"车辆 {vehicle_id} 不存在"}
        snapshot = self.vehicle_snapshot(vehicle_id)
        if vehicle["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
            departure = next(
                (d for d in store.rows(DEPARTURES) if d["车辆id"] == vehicle_id), None
            )
            return {
                "ok": True, "车辆id": vehicle_id, "能否发车": False,
                "结论": "车辆已出发，名单与时间已锁定，不可重复发车",
                "出发记录": departure,
            }
        blockers: list[str] = []
        if snapshot["空余座位"] < 0:
            blockers.append(f"座位超员 {-snapshot['空余座位']} 人")
        if snapshot["空余行李"] < 0:
            blockers.append(f"行李超量 {-snapshot['空余行李']} 件")
        waiting = snapshot["待乘未到"]
        if waiting:
            blockers.append(
                "仍有待乘宾客未到：" + "、".join(item["宾客姓名"] for item in waiting)
                + "，需先接入或标记未接到后才能起步"
            )
        return {
            "ok": True, "车辆id": vehicle_id,
            "车辆状态": vehicle["车辆状态"], "能否发车": not blockers,
            "阻塞原因": blockers,
            "已占座位": snapshot["已占座位"], "座位容量": vehicle["座位容量"],
            "已占行李": snapshot["已占行李"], "行李容量": vehicle["行李容量"],
            "车上名单": snapshot["车上名单"], "待乘未到": waiting,
        }

    # ------------------------------------------------------------ 批次换乘
    def submit_transfer_batch(
        self, requests: list[dict[str, Any]], *, batch_no: str | None = None,
        operator: str | None = None,
    ) -> dict[str, Any]:
        if not requests:
            return {"ok": False, "message": "换乘名单为空，至少需要一条待乘记录"}
        ride_ids = [int(item["ride_id"]) for item in requests]
        duplicated = sorted({rid for rid in ride_ids if ride_ids.count(rid) > 1})
        if duplicated:
            return {"ok": False, "message": f"同一批次内宾客重复出现：{duplicated}"}

        with store.edit_many(COLLECTIONS) as txn:
            if batch_no:
                existing = next(
                    (b for b in txn[BATCHES] if b["批次号"] == batch_no), None
                )
                if existing is not None:
                    # 幂等：重复提交原样回执，每位宾客只确认一次，不重写已更新安排。
                    return {
                        "ok": True, "幂等命中": True,
                        "message": f"批次 {batch_no} 已处理，重复提交不再重复确认",
                        "batch": existing,
                    }
            batch_id = self._next_id(txn[BATCHES])
            batch_no = batch_no or f"TB-{batch_id:04d}"
            receipts: list[dict[str, Any]] = []
            for seq, request in enumerate(requests, start=1):
                receipts.append(
                    self._transfer_one(txn, int(request["ride_id"]),
                                       int(request["target_vehicle_id"]),
                                       batch_no, batch_id, seq)
                )
            confirmed = [r for r in receipts if r["结果"] == "已确认"]
            failed = [r for r in receipts if r["结果"] != "已确认"]
            batch = {
                "id": batch_id,
                "批次号": batch_no,
                "提交时间": _now(),
                "经办人": operator or "调度员",
                "申请人数": len(requests),
                "确认人数": len(confirmed),
                "未换成人数": len(failed),
                "批次状态": "全部完成" if not failed else (
                    "部分完成" if confirmed else "全部未完成"),
                "换车回执": receipts,
            }
            txn[BATCHES].append(batch)
            self._refresh_gates(txn, reason=f"换乘批次 {batch_no}")
            return {
                "ok": True, "幂等命中": False,
                "message": (f"批次 {batch_no} 已确认 {len(confirmed)} 人，"
                            f"{len(failed)} 人未换成"),
                "batch": batch,
            }

    def _transfer_one(
        self, txn: dict[str, list[dict[str, Any]]], ride_id: int,
        target_vehicle_id: int, batch_no: str, batch_id: int, seq: int,
    ) -> dict[str, Any]:
        receipt = {
            "回执编号": f"RC-{batch_id:04d}-{seq:02d}",
            "ride_id": ride_id, "目标车辆id": target_vehicle_id,
            "结果": "未换成", "原因": "",
        }
        ride = next((r for r in txn[RIDES] if r["id"] == ride_id), None)
        if ride is None:
            receipt["原因"] = "待乘记录不存在或已归档"
            return receipt
        receipt.update({
            "宾客姓名": ride["宾客姓名"], "乘车分组": ride["乘车分组"],
            "源车辆id": ride["车辆id"], "行李件数": ride["行李件数"],
            "安排版本": ride["安排版本"],
        })
        target = next(
            (v for v in txn[VEHICLES] if v["id"] == target_vehicle_id), None
        )
        source = next(
            (v for v in txn[VEHICLES] if v["id"] == ride["车辆id"]), None
        )
        if target is None:
            receipt["原因"] = f"目标车辆 {target_vehicle_id} 不存在"
            return receipt
        if ride["车辆id"] == target_vehicle_id:
            receipt["原因"] = "目标车辆与当前车辆相同，无需换乘"
            return receipt
        if ride["状态"] == "已换车" or ride.get("换车批次号"):
            receipt["原因"] = (f"已在批次 {ride.get('换车批次号')} 完成换车确认，"
                              "补办不得覆盖已更新安排")
            return receipt
        if ride["状态"] not in ("已登车", "待乘"):
            receipt["原因"] = (f"当前状态为「{ride['状态']}」，"
                              "待乘/已登车记录才可签出换车回执")
            return receipt
        if ride["状态"] == "已登车" and source and source["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
            receipt["原因"] = f"源车辆 {source['登记编号']} 已出发，实际名单锁定，禁止换车"
            return receipt
        if target["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
            receipt["原因"] = f"目标车辆 {target['登记编号']} 已出发，停止登车"
            return receipt
        if self._guest_elsewhere(ride["宾客姓名"], exclude_ride_id=ride["id"],
                                 rows=txn[RIDES], target_vehicle_id=target_vehicle_id):
            receipt["原因"] = "该宾客已在其他车辆的确认名单中，禁止一车两登"
            return receipt
        # 座位与行李必须一起核查；容量按本批次已成功的换乘滚动计算。
        snapshot = self._snapshot_in(txn, target_vehicle_id)
        if snapshot["空余座位"] < 1:
            receipt["原因"] = (f"目标车辆 {target['登记编号']} 座位不足 "
                              f"（容量 {target['座位容量']}，已占 {snapshot['已占座位']}）")
            return receipt
        if snapshot["空余行李"] < int(ride["行李件数"]):
            receipt["原因"] = (f"目标车辆 {target['登记编号']} 行李舱不足 "
                              f"（空余 {snapshot['空余行李']} 件，需要 {ride['行李件数']} 件）")
            return receipt

        # 核查通过：对照整组行李去向随人签出，记录版本化、可审计。
        ride.setdefault("安排历史", []).append({
            "版本": ride["安排版本"], "车辆id": ride["车辆id"],
            "状态": ride["状态"], "时间": ride.get("登车时间"),
            "去向": "批次换乘签出", "批次号": batch_no,
        })
        ride["车辆id"] = target_vehicle_id
        ride["安排版本"] = int(ride["安排版本"]) + 1
        ride["换车批次号"] = batch_no
        ride["换车时间"] = _now()
        # 换乘只改车辆归属，不改变宾客本身的登车状态（待乘者仍待乘、已登车者仍已登车）。
        after = self._snapshot_in(txn, target_vehicle_id)
        receipt.update({
            "结果": "已确认", "原因": "",
            "安排版本": ride["安排版本"],
            "换车时间": ride["换车时间"],
            "目标空余座位": after["空余座位"],
            "目标空余行李": after["空余行李"],
        })
        return receipt

    # ------------------------------------------------------------ 发车与抵达
    def depart(
        self, vehicle_id: int, *, departed_at: str | None = None,
        abandon_ride_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        abandon_ride_ids = abandon_ride_ids or []
        with store.edit_many(COLLECTIONS) as txn:
            vehicle = next((v for v in txn[VEHICLES] if v["id"] == vehicle_id), None)
            if vehicle is None:
                return {"ok": False, "message": f"车辆 {vehicle_id} 不存在"}
            if vehicle["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
                return {"ok": False,
                        "message": "车辆已出发，实际人员与时间已保留，不可重复发车"}
            occupying = [
                ride for ride in txn[RIDES]
                if ride["车辆id"] == vehicle_id
                and ride["状态"] in OCCUPYING_STATUSES
            ]
            seat_used = len(occupying)
            luggage_used = sum(int(ride["行李件数"]) for ride in occupying)
            if seat_used > int(vehicle["座位容量"]):
                return {"ok": False,
                        "message": f"座位超员 {seat_used - vehicle['座位容量']} 人，禁止发车"}
            if luggage_used > int(vehicle["行李容量"]):
                return {"ok": False,
                        "message": f"行李超量 {luggage_used - vehicle['行李容量']} 件，禁止发车"}
            waiting = [ride for ride in occupying if ride["状态"] == "待乘"]
            unresolved = [ride for ride in waiting if ride["id"] not in abandon_ride_ids]
            if unresolved:
                return {
                    "ok": False,
                    "message": "仍有待乘宾客未处理："
                               + "、".join(ride["宾客姓名"] for ride in unresolved)
                               + "；请接人或在放弃等候名单中标记未接到",
                }
            stamp = departed_at or _now()
            # 先把车辆置为已出发，落单者的备选车计算才不会把本车再推荐出去。
            vehicle["车辆状态"] = "已出发"
            vehicle["出发时间"] = stamp
            missing_manifests = []
            for ride in waiting:
                if ride["id"] in abandon_ride_ids:
                    ride["状态"] = "未接到"
                    ride["未接到时间"] = stamp
                    options = self._options_in(txn, ride)
                    ride["备选安排"] = options
                    missing_manifests.append({
                        "ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
                        "乘车分组": ride["乘车分组"], "行李件数": ride["行李件数"],
                        "下一个有资格的安排": options[0] if options else None,
                    })
            manifest = [
                {"ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
                 "乘车分组": ride["乘车分组"], "行李件数": ride["行李件数"],
                 "安排版本": ride["安排版本"], "登车时间": ride.get("登车时间"),
                 "换车批次号": ride.get("换车批次号")}
                for ride in occupying if ride["状态"] == "已登车"
            ]
            departure = {
                "id": self._next_id(txn[DEPARTURES]),
                "车辆id": vehicle_id, "登记编号": vehicle["登记编号"],
                "出发时间": stamp,
                "实际人员": manifest, "实发人数": len(manifest),
                "未接到人员": missing_manifests,
                "座位占用": len(manifest), "座位容量": vehicle["座位容量"],
                "行李占用": sum(int(item["行李件数"]) for item in manifest),
                "行李容量": vehicle["行李容量"],
            }
            txn[DEPARTURES].append(departure)
            self._refresh_gates(txn, reason=f"车辆 {vehicle['登记编号']} 发车")
            return {"ok": True, "message": f"{vehicle['登记编号']} 已发车，名单已锁定",
                    "departure": departure}

    def mark_arrival(self, vehicle_id: int, *, arrived_at: str | None = None) -> dict[str, Any]:
        with store.edit_many(COLLECTIONS) as txn:
            vehicle = next((v for v in txn[VEHICLES] if v["id"] == vehicle_id), None)
            if vehicle is None:
                return {"ok": False, "message": f"车辆 {vehicle_id} 不存在"}
            if vehicle["车辆状态"] not in DEPARTED_VEHICLE_STATUSES:
                return {"ok": False, "message": "车辆尚未发车，不能登记抵达"}
            if vehicle["车辆状态"] == "已抵达":
                return {"ok": True, "message": f"{vehicle['登记编号']} 已登记过抵达，无需重复登记"}
            stamp = arrived_at or _now()
            arrived = []
            for ride in txn[RIDES]:
                if ride["车辆id"] == vehicle_id and ride["状态"] == "已登车":
                    ride["状态"] = "已抵达"
                    ride["抵达时间"] = stamp
                    arrived.append(ride["id"])
            vehicle["车辆状态"] = "已抵达"
            vehicle["抵达时间"] = stamp
            self._refresh_gates(txn, reason=f"车辆 {vehicle['登记编号']} 抵达")
            return {"ok": True, "message": f"{vehicle['登记编号']} 抵达 {len(arrived)} 人",
                    "抵达ride_ids": arrived}

    # ------------------------------------------------------------ 排期闸口
    def check_gate(self, gate_id: int) -> dict[str, Any]:
        with store.edit_many(COLLECTIONS) as txn:
            gate = next((g for g in txn[GATES] if g["id"] == gate_id), None)
            if gate is None:
                return {"ok": False, "message": f"排期闸口 {gate_id} 不存在"}
            gate["已核验"] = True
            self._refresh_gates(txn, reason="排期统筹人工核验")
            if gate["闸口状态"] != "已放行":
                gate["闸口状态"] = "挂起"
            snapshot = self._gate_snapshot_in(txn, gate)
            return {
                "ok": True,
                "可放行": snapshot["可放行"],
                "message": ("前置条件已到齐，可以放行" if snapshot["可放行"]
                            else f"还差 {len(snapshot['未到人员'])} 人未抵达，依赖环节暂停"),
                "gate": snapshot,
            }

    def _refresh_gates(self, txn: dict[str, list[dict[str, Any]]], *, reason: str) -> None:
        for gate in txn[GATES]:
            rides = [ride for ride in txn[RIDES]
                     if ride["乘车分组"] == gate["乘车分组"]]
            arrived = [ride for ride in rides if ride["状态"] == "已抵达"]
            gate["应到人数"] = len(rides)
            gate["已抵达人数"] = len(arrived)
            gate["未到人员"] = [
                self._ride_arrow_in(txn, ride)
                for ride in rides if ride["状态"] != "已抵达"
            ]
            gate["最近回执依据"] = reason
            gate["更新时间"] = _now()
            if not gate["未到人员"] and gate["闸口状态"] != "已放行":
                gate["闸口状态"] = "已放行"
                gate["放行时间"] = _now()

    # ------------------------------------------------------------------ 工具
    def _gate_snapshot_in(
        self, txn: dict[str, list[dict[str, Any]]], gate: dict[str, Any]
    ) -> dict[str, Any]:
        missing = gate.get("未到人员", [])
        return {
            **gate,
            "可放行": not missing,
            "暂停环节": gate.get("受控环节", []) if missing else [],
        }

    def _ride_arrow(self, ride: dict[str, Any]) -> dict[str, Any]:
        vehicle = self._find(VEHICLES, ride["车辆id"]) or {}
        return self._arrow_fields(ride, vehicle)

    def _ride_arrow_in(
        self, txn: dict[str, list[dict[str, Any]]], ride: dict[str, Any]
    ) -> dict[str, Any]:
        vehicle = next((v for v in txn[VEHICLES] if v["id"] == ride["车辆id"]), {})
        return self._arrow_fields(ride, vehicle)

    @staticmethod
    def _arrow_fields(ride: dict[str, Any], vehicle: dict[str, Any]) -> dict[str, Any]:
        return {
            "ride_id": ride["id"], "宾客姓名": ride["宾客姓名"],
            "状态": ride["状态"], "车辆id": ride["车辆id"],
            "车辆登记编号": vehicle.get("登记编号"),
            "车辆预计到达": vehicle.get("到达时间"),
            "安排版本": ride["安排版本"], "换车批次号": ride.get("换车批次号"),
        }

    def _options_in(
        self, txn: dict[str, list[dict[str, Any]]], ride: dict[str, Any]
    ) -> list[dict[str, Any]]:
        options = []
        for vehicle in txn[VEHICLES]:
            # 备选只看其他车辆；宾客自己的记录不占备选车容量，无需再扣减。
            if vehicle["id"] == ride["车辆id"]:
                continue
            if vehicle["车辆状态"] in DEPARTED_VEHICLE_STATUSES:
                continue
            snapshot = self._snapshot_in(txn, vehicle["id"])
            if snapshot["空余座位"] < 1:
                continue
            if snapshot["空余行李"] < int(ride["行李件数"]):
                continue
            options.append({
                "车辆id": vehicle["id"], "登记编号": vehicle["登记编号"],
                "车辆型号": vehicle["车辆型号"], "司机安排": vehicle["司机安排"],
                "预计到达": vehicle["到达时间"],
                "空余座位": snapshot["空余座位"], "空余行李": snapshot["空余行李"],
            })
        options.sort(key=lambda item: (item["预计到达"], item["车辆id"]))
        return options

    @staticmethod
    def _snapshot_in(
        txn: dict[str, list[dict[str, Any]]], vehicle_id: int
    ) -> dict[str, int]:
        vehicle = next(v for v in txn[VEHICLES] if v["id"] == vehicle_id)
        occupying = [
            ride for ride in txn[RIDES]
            if ride["车辆id"] == vehicle_id and ride["状态"] in OCCUPYING_STATUSES
        ]
        seat_used = len(occupying)
        luggage_used = sum(int(ride["行李件数"]) for ride in occupying)
        return {
            "已占座位": seat_used,
            "空余座位": int(vehicle["座位容量"]) - seat_used,
            "已占行李": luggage_used,
            "空余行李": int(vehicle["行李容量"]) - luggage_used,
        }

    @staticmethod
    def _guest_elsewhere(
        guest_name: str, *, exclude_ride_id: int,
        rows: list[dict[str, Any]] | None = None,
        target_vehicle_id: int | None = None,
    ) -> bool:
        """已登车宾客不得出现在另一辆车的确认名单（防一车两登）。"""
        rows = store.rows(RIDES) if rows is None else rows
        for ride in rows:
            if ride["id"] == exclude_ride_id:
                continue
            if ride["宾客姓名"] != guest_name:
                continue
            if ride["状态"] not in OCCUPYING_STATUSES:
                continue
            if target_vehicle_id is None or ride["车辆id"] == target_vehicle_id:
                return True
        return False

    @staticmethod
    def _find(collection: str, entry_id: int) -> dict[str, Any] | None:
        return next((row for row in store.rows(collection) if row["id"] == entry_id), None)

    @staticmethod
    def _next_id(rows: list[dict[str, Any]]) -> int:
        return max((int(row.get("id", 0)) for row in rows), default=0) + 1


dispatch_service = TransportDispatchService()
