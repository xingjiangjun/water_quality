from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from app.api.v1.router import api_router
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(app):
    import asyncio
    worker = None
    supervisor = None
    if get_settings().shadow_worker_enabled:
        from app.services.shadow_worker import start
        worker = start()
        async def supervise():
            nonlocal worker
            while True:
                await asyncio.sleep(5)
                process, stop = worker
                from app.services.shadow_worker import stalled
                if process.is_alive() and await asyncio.to_thread(stalled, process.pid):
                    process.terminate()
                    await asyncio.to_thread(process.join, 2)
                if not process.is_alive():
                    await asyncio.to_thread(process.join, 1)
                    worker = start()
        supervisor = asyncio.create_task(supervise())
    try:
        yield
    finally:
        if supervisor:
            supervisor.cancel()
            try:
                await supervisor
            except asyncio.CancelledError:
                pass
        if worker:
            process, stop = worker
            stop.set()
            # The lease remains durable if an inference must be interrupted.
            await asyncio.to_thread(process.join, 5)
            if process.is_alive():
                process.terminate()
                await asyncio.to_thread(process.join, 2)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        lifespan=lifespan,
        title="水质混凝投药与矾花图像预测平台 API",
        description=(
            "水处理混凝投药辅助决策原型系统。"
            "所有模型输出仅用于辅助决策，不直接控制投药设备。"
            "预测由各任务激活的训练模型提供；未激活模型时相关接口返回提示而非 mock 兜底。"
        ),
        version=settings.app_version,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)
    return app


app = create_app()
