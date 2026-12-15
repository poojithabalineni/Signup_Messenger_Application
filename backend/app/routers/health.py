from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db

router = APIRouter(prefix="/api/health", tags=["HEALTH"])


@router.get("", summary="Check application health")
async def health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
        database_status = "connected"
    except Exception:
        database_status = "disconnected"
    return {
        "status": "healthy" if database_status == "connected" else "degraded",
        "application": "LAN Messenger",
        "database": database_status,
    }
