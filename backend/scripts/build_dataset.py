"""数据清洗流水线 CLI 入口。

核心逻辑在 app/services/pipeline_service.py（与数据中心页面的 API 共用）。
文件来源：data_samples/（手动放置）+ storage/raw_uploads/（网页上传），自动扫描合并。

用法（在 backend 目录下执行）：
    .venv/bin/python scripts/build_dataset.py [--lag-minutes 48] [--concentration 0.294] [--year 2025]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.core.constants import EFFLUENT_LAG_MINUTES  # noqa: E402
from app.core.units import DEFAULT_PAC_CONCENTRATION_KG_PER_L  # noqa: E402
from app.services import pipeline_service  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="水厂数据清洗与滞后对齐流水线")
    parser.add_argument("--lag-minutes", type=int, default=EFFLUENT_LAG_MINUTES)
    parser.add_argument("--concentration", type=float, default=DEFAULT_PAC_CONCENTRATION_KG_PER_L)
    parser.add_argument("--year", type=int, default=2025, help="加药指标表所属年份")
    args = parser.parse_args()

    report = pipeline_service.run_pipeline(
        lag_minutes=args.lag_minutes,
        concentration=args.concentration,
        year=args.year,
    )
    for i, step in enumerate(report["steps"], 1):
        print(f"=== {i}. {step['title']} ===")
        print(f"  {step['detail']}")
    print("完成。")


if __name__ == "__main__":
    main()
