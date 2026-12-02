"""婚车调度专用路由：跨车批次换乘、发车锁定、抵达登记、未接到备选与排期闸口。

通用资源路由只处理单条记录动作；批次换乘是多集合领域事务，
全部业务判断放在 TransportDispatchService，路由层只做参数转换。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from app.schemas import ArrivalPayload, DeparturePayload, ReassignPayload, TransferBatchPayload
from app.services.transport_dispatch import dispatch_service

router = APIRouter(prefix="/api/transport-dispatch", tags=["婚车批次换乘"])


@router.get("/vehicles")
def list_vehicles() -> dict[str, Any]:
    return {"items": dispatch_service.list_vehicles()}


@router.get("/vehicles/{vehicle_id}/readiness")
def departure_readiness(vehicle_id: int) -> dict[str, Any]:
    return dispatch_service.departure_readiness(vehicle_id)


@router.get("/rides")
def list_rides(
    group: str | None = None, vehicle_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    return {"items": dispatch_service.list_rides(
        group=group, vehicle_id=vehicle_id, status=status)}


@router.get("/rides/{ride_id}/next-arrangement")
def next_arrangement(ride_id: int) -> dict[str, Any]:
    return dispatch_service.next_arrangements(ride_id)


@router.post("/rides/{ride_id}/reassign")
def reassign_missing(ride_id: int, payload: ReassignPayload) -> dict[str, Any]:
    return dispatch_service.reassign_missing(ride_id, payload.target_vehicle_id)


@router.get("/transfer-batches")
def list_batches() -> dict[str, Any]:
    return {"items": dispatch_service.list_batches()}


@router.post("/transfer-batches")
def submit_transfer_batch(payload: TransferBatchPayload) -> dict[str, Any]:
    return dispatch_service.submit_transfer_batch(
        [item.model_dump() for item in payload.requests],
        batch_no=payload.batch_no, operator=payload.operator,
    )


@router.post("/vehicles/{vehicle_id}/departure")
def depart(vehicle_id: int, payload: DeparturePayload) -> dict[str, Any]:
    return dispatch_service.depart(
        vehicle_id, departed_at=payload.departed_at,
        abandon_ride_ids=payload.abandon_ride_ids,
    )


@router.post("/vehicles/{vehicle_id}/arrival")
def mark_arrival(vehicle_id: int, payload: ArrivalPayload) -> dict[str, Any]:
    return dispatch_service.mark_arrival(vehicle_id, arrived_at=payload.arrived_at)


@router.get("/gates")
def list_gates() -> dict[str, Any]:
    return {"items": dispatch_service.list_gates()}


@router.post("/gates/{gate_id}/check")
def check_gate(gate_id: int) -> dict[str, Any]:
    return dispatch_service.check_gate(gate_id)
