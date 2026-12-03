"""Standalone FastAPI microservice for the TideProof AI/ML Engine.

Does not modify or mount onto the existing TideProof backend; runs independently on its own port.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException

from tideproof_ai_engine.carbon.estimator import estimate_mangrove_carbon
from tideproof_ai_engine.config import ARTIFACTS_DIR
from tideproof_ai_engine.evaluation.plot_evaluator import evaluate_plot
from tideproof_ai_engine.schemas import CarbonEstimateRequest, PlotEvaluationRequest

app = FastAPI(
    title="TideProof Independent AI/ML Engine",
    version="0.1.0-standalone",
    description=(
        "Real Sentinel-2 L2A + Sentinel-1 RTC + ESA WorldCover mangrove segmentation, "
        "plot evaluation, multi-date change detection, and scientific carbon estimation API."
    ),
)


@app.get("/health")
def health() -> dict[str, Any]:
    """Liveness and trained-artifact availability check."""
    metrics_exists = (ARTIFACTS_DIR / "metrics.json").exists()
    unet_exists = (ARTIFACTS_DIR / "mangrove_unet.pt").exists()
    return {
        "status": "ok",
        "service": "tideproof-ai-engine",
        "artifacts_ready": bool(metrics_exists and unet_exists),
    }


@app.get("/api/v1/model-info")
def model_info() -> dict[str, Any]:
    """Return trained model architecture, normalization schema, and geo-independent test metrics."""
    metrics_path = ARTIFACTS_DIR / "metrics.json"
    if not metrics_path.exists():
        raise HTTPException(
            status_code=503,
            detail="Model artifacts not found. Run `python -m tideproof_ai_engine.models.train` first.",
        )
    return json.loads(metrics_path.read_text(encoding="utf-8"))


@app.post("/api/v1/evaluate-plot")
def api_evaluate_plot(payload: PlotEvaluationRequest) -> dict[str, Any]:
    """Evaluate a supplied GeoJSON Polygon across real Sentinel-2/1 imagery and trained AI models."""
    try:
        return evaluate_plot(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Evaluation failure: {exc}") from exc


@app.post("/api/v1/carbon-estimate")
def api_carbon_estimate(payload: CarbonEstimateRequest) -> dict[str, Any]:
    """Compute IPCC Tier-1/2/3 carbon estimates cleanly separated from satellite measurements."""
    return estimate_mangrove_carbon(
        mangrove_area_ha=payload.mangrove_area_ha,
        model_confidence=payload.model_confidence,
        climate_zone=payload.climate_zone,
        field_measurements=payload.field_measurements,
    )
