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
