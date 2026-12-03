"""Import a copied offline floc-frame ZIP into the current image centre."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.floc_bundle import import_bundle


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="现场 export_receiver.bat 生成的ZIP文件")
    args = parser.parse_args()
    try:
        report = import_bundle(args.bundle.resolve())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("\n[完成] 数据已登记到现有图片中心；重复导入不会重复保存")
        return 0
    except Exception as exc:
        print("[错误] %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
