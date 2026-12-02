"""业务路由汇总：婚车批次换乘等专用路由先注册，通用模块资源路由兜底。"""
from __future__ import annotations

from app.routers import resource, transport_dispatch

ROUTERS = [transport_dispatch, resource]
