"""Aggregated v1 router."""

from __future__ import annotations

from fastapi import APIRouter

from . import biosim, discovery, molecular, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(molecular.router)
api_router.include_router(biosim.router)
api_router.include_router(discovery.router)

__all__ = ["api_router"]
