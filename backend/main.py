import asyncio
import os
import sys
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
import uvicorn

BACKEND_DIR = str(Path(__file__).resolve().parent)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from api.routes_backtest import router as backtest_router
from api.routes_signals import router as signals_router
from api.routes_watchlist import router as watchlist_router


def create_app() -> FastAPI:
    app = FastAPI(title="Opportunity Radar API")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(backtest_router, prefix="/api/backtest")
    app.include_router(signals_router, prefix="/api/signals")
    app.include_router(watchlist_router, prefix="/api/watchlist")

    @app.on_event("startup")
    async def startup_event():
        if os.getenv("VERCEL"):
            logger.info("Running on Vercel - Skipping background scheduler.")
            return

        try:
            from orchestrator import orchestrator

            asyncio.create_task(orchestrator.start())
            logger.info("Backend services started.")
        except Exception as e:
            logger.error(f"Startup error: {e}")

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/jobs/filing")
    async def trigger_filing_job():
        from orchestrator import orchestrator

        logger.info("Manual trigger for Filing Pipeline")
        if os.getenv("VERCEL"):
            return await orchestrator.run_filing_pipeline()
        asyncio.create_task(orchestrator.run_filing_pipeline())
        return {"status": "Filing pipeline triggered"}

    @app.get("/api/jobs/daily_events")
    async def trigger_daily_events_job():
        from orchestrator import orchestrator

        logger.info("Manual trigger for Daily Events Pipeline")
        if os.getenv("VERCEL"):
            return await orchestrator.run_daily_events_pipeline()
        asyncio.create_task(orchestrator.run_daily_events_pipeline())
        return {"status": "Daily events pipeline triggered"}

    return app


if __name__ == "__main__":
    logger.add("logs/app.log")
    app = create_app()
    uvicorn.run(app, host="0.0.0.0", port=8000)
