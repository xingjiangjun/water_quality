"""Export the implemented API contract without starting the app lifespan or jobs.

Run from backend: .venv/bin/python scripts/export_integration_contract.py
Only generated documentation is written; no inference/training endpoint is called.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.main import app  # noqa: E402


def build_inventory(schema: dict) -> str:
    lines = [
        "# 当前实现接口索引",
        "",
        "此文件从 FastAPI OpenAPI 自动生成，仅描述当前实现，不代表集成改造已经完成。",
        "请求和返回字段的完整定义见同目录 openapi-current.json；业务语义及限制见 current-api.md。",
        "无明确响应模型的接口可能只声明 object，不能据此认为返回字段已形成稳定契约。",
        "",
        "| 方法 | 完整路径 | 请求格式 | 查询参数 |",
        "| --- | --- | --- | --- |",
    ]
    count = 0
    for path, item in sorted(schema["paths"].items()):
        for method, operation in sorted(item.items()):
            if method not in {"get", "post", "put", "patch", "delete", "options", "head"}:
                continue
            content = operation.get("requestBody", {}).get("content", {})
            queries = [p["name"] for p in operation.get("parameters", []) if p["in"] == "query"]
            lines.append(f"| {method.upper()} | `{path}` | {', '.join(content) or '—'} | {', '.join(queries) or '—'} |")
            count += 1
    lines.extend(["", f"共 {count} 个 HTTP 操作。不包含独立 8765 抽帧接收服务，其协议见 frame-integration.md。", ""])
    return "\n".join(lines)


def export(output: Path) -> None:
    schema = app.openapi()
    output.mkdir(parents=True, exist_ok=True)
    (output / "openapi-current.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (output / "routes-current.md").write_text(build_inventory(schema), encoding="utf-8")
    print(f"Exported current OpenAPI and route inventory to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=BACKEND.parent / "docs" / "integration")
    export(parser.parse_args().output.resolve())
