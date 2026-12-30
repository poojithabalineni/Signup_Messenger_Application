import logging
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db

router = APIRouter(prefix="/api/health", tags=["HEALTH"])
logger = logging.getLogger(__name__)


@router.get("", summary="Check application health")
async def health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        database_status = "connected"
    except SQLAlchemyError as exc:
        logger.warning("Health check database probe failed: %s", type(exc).__name__)
        database_status = "disconnected"
    return {
        "status": "healthy" if database_status == "connected" else "degraded",
        "application": "LAN Messenger",
        "database": database_status,
    }
