"""Isolated smoke check of packaged real models and API contract.

Run from backend with this package's virtual environment. Does not start a server,
train/activate models, or write into the deployed runtime. Test inputs/images are
synthetic and only verify integration, NOT water-treatment accuracy.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def main():
    original_cwd = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="water-handoff-check-") as folder:
        os.chdir(folder)
        os.environ["SHADOW_WORKER_ENABLED"] = "false"
        os.environ["UPLOAD_DIR"] = str(Path(folder) / "uploads")
        try:
            import numpy as np
            from PIL import Image
            from fastapi.testclient import TestClient
            from app.main import app
            from app.ml import active_model, registry
            from app.services import floc_features

            client = TestClient(app)  # no lifespan worker
            report = {"synthetic_inputs": True, "checks": {}}
            def request(method, path, **kwargs):
                response = client.request(method, path, **kwargs)
                assert response.status_code == 200, (path, response.status_code, response.text)
                report["checks"][path] = {"http_status": response.status_code}
                return response.json()

            request("GET", "/api/v1/health")
            status = request("GET", "/api/v1/models/status")
            assert len(status["slots"]) == 4 and all(s["active"] for s in status["slots"])
            schema = request("GET", "/openapi.json")
            expected = json.loads((BACKEND.parent / "docs/integration/openapi-current.json").read_text(encoding="utf-8"))
            assert schema == expected, "OpenAPI snapshot differs from packaged code"
            water = dict(sample_time="2026-11-18T10:35:58+08:00", raw_turbidity=6.5,
                         raw_temperature=27.0, raw_ph=7.9, flow_rate=1626.0)
            prediction = request("POST", "/api/v1/predictions/effluent-turbidity",
                                 json={**water, "coagulant_dosage_kg_per_kt": 42.0})
            assert math.isfinite(prediction["predicted_effluent_turbidity"])
            assert datetime.fromisoformat(prediction["target_time"]) == datetime.fromisoformat(water["sample_time"]) + timedelta(minutes=48)
            dosage = request("POST", "/api/v1/dosage/recommendation",
                             json={**water, "target_effluent_turbidity": 0.3})
            assert dosage["candidate_curve"]
            assert all(math.isfinite(p["predicted_effluent_turbidity"]) for p in dosage["candidate_curve"])
            report["dosage_note"] = "HTTP success is not evidence of a usable recommendation; inspect sensitivity and feasibility."

            # Deterministic texture, not a real floc photograph and not a model-quality sample.
            pixels = np.random.default_rng(48).integers(40, 141, (320, 480), dtype=np.uint8)
            buffer = io.BytesIO()
            Image.fromarray(pixels).save(buffer, format="JPEG", quality=95)
            content = buffer.getvalue()
            image_path = Path(folder) / "synthetic.jpg"
            image_path.write_bytes(content)
            files = {"file": ("synthetic.jpg", content, "image/jpeg")}
            image_result = request("POST", "/api/v1/images/floc-assessment", files=files,
                                   data={"image_time": "2026-11-18T10:59:58+08:00"})
            multimodal = request("POST", "/api/v1/multimodal/predict", files=files,
                                 data={**water, "coagulant_dosage_kg_per_kt": 42.0})
            assert multimodal["prediction_status"] == "ok"
            assert math.isfinite(multimodal["predicted_effluent_turbidity"])
            features = {**water, "coagulant_dosage_kg_per_kt": 42.0,
                        "clarifier_turbidity": 0.25, **floc_features.extract_features(image_path)}
            # Exercise every shipped joblib, including linked auxiliary artifacts.
            report["models"] = []
            for experiment in registry.list_experiments():
                result = active_model._predict(features, experiment["target_task"], experiment["experiment_id"])
                assert result and math.isfinite(result["prediction"]), experiment["experiment_id"]
                report["models"].append({"experiment_id": experiment["experiment_id"], "prediction": result["prediction"]})
            report["prediction_example"] = prediction
            report["multimodal_example"] = multimodal
            report["image_example"] = image_result
            print(json.dumps(report, ensure_ascii=False, indent=2))
            client.close()
        finally:
            os.chdir(original_cwd)


if __name__ == "__main__":
    main()
