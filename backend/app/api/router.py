"""Central API router registering all Smart Residence domain route modules under /api."""

from fastapi import APIRouter

from app.api.routes import auth, incidents, operations, organization, property as prop_routes, work_orders


api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(prop_routes.router)
api_router.include_router(organization.router)
api_router.include_router(incidents.router)
api_router.include_router(work_orders.router)
api_router.include_router(operations.router)
