from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="水质混凝投药与矾花图像预测平台 API",
        description=(
            "水处理混凝投药辅助决策原型系统。"
            "所有模型输出仅用于辅助决策，不直接控制投药设备。"
            "当前模型均为 mock 实现，用于网站框架与 API 契约演示。"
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
