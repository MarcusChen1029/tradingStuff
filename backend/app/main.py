from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import events_routes, live_routes, market_routes, models_routes, ws
from app.config import settings
from app.db.session import init_db
from app.deps import set_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    set_loop(asyncio.get_running_loop())
    yield


app = FastAPI(title="Trading ML Studio", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(models_routes.router)
app.include_router(live_routes.router)
app.include_router(market_routes.router)
app.include_router(events_routes.router)
app.include_router(ws.router)
