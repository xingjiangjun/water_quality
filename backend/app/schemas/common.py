from typing import Literal

from pydantic import BaseModel

RiskLevel = Literal["low", "medium", "high", "unknown"]


class ExplanationItem(BaseModel):
    """单条预测解释，feature 为英文字段名，effect 为面向运行人员的中文说明。"""

    feature: str
    effect: str
