"""Model loading and spatial/pixel inference for arbitrary GeoJSON AOI grids."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

import joblib
import numpy as np
import torch
import torch.nn.functional as F

from tideproof_ai_engine.config import ARTIFACTS_DIR
from tideproof_ai_engine.models.architectures import (
    MODEL_CHANNEL_NAMES,
    MangroveUNet,
    prepare_model_tensor,
)


@lru_cache(maxsize=1)
def load_trained_bundle() -> dict[str, Any]:
    """Load saved weights, normalization stats, and thresholds from artifacts/."""
    stats_path = ARTIFACTS_DIR / "normalization_stats.json"
    cfg_path = ARTIFACTS_DIR / "training_config.json"
    unet_path = ARTIFACTS_DIR / "mangrove_unet.pt"
    rf_path = ARTIFACTS_DIR / "mangrove_rf.joblib"
    hgb_path = ARTIFACTS_DIR / "mangrove_hgbdt.joblib"

    if not (stats_path.exists() and cfg_path.exists() and unet_path.exists()):
        raise FileNotFoundError(
            "Trained AI engine artifacts not found in tideproof_ai_engine/artifacts/. "
            "Run `python -m tideproof_ai_engine.models.train` first."
        )

    stats = json.loads(stats_path.read_text(encoding="utf-8"))
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ckpt = torch.load(unet_path, map_location=device, weights_only=True)
    unet = MangroveUNet(
        in_channels=int(ckpt.get("in_channels", len(MODEL_CHANNEL_NAMES))),
        base_ch=int(ckpt.get("base_ch", 32)),
    ).to(device)
    unet.load_state_dict(ckpt["model_state_dict"])
    unet.eval()

    rf = joblib.load(rf_path) if rf_path.exists() else None
    hgb = joblib.load(hgb_path) if hgb_path.exists() else None

    return {
        "stats": stats,
        "config": cfg,
        "device": device,
        "unet": unet,
        "rf": rf,
        "hgb": hgb,
    }


def _pad_to_multiple(tensor: torch.Tensor, mult: int = 16, min_size: int = 32) -> tuple[torch.Tensor, int, int]:
    """Reflect/replicate-pad (1, C, H, W) tensor so H and W are >= min_size and divisible by mult."""
    _, _, h, w = tensor.shape
    target_h = max(min_size, ((h + mult - 1) // mult) * mult)
    target_w = max(min_size, ((w + mult - 1) // mult) * mult)
    pad_h = target_h - h
    pad_w = target_w - w
    if pad_h == 0 and pad_w == 0:
        return tensor, h, w
    mode = "reflect" if (h > pad_h and w > pad_w) else "replicate"
    padded = F.pad(tensor, (0, pad_w, 0, pad_h), mode=mode)
    return padded, h, w


def predict_mangrove_probabilities(
    feature_bundle: dict[str, Any],
    model_name: str = "auto",
) -> dict[str, Any]:
    """Run spatial/pixel mangrove probability prediction on a feature_cube bundle."""
    bundle = load_trained_bundle()
    cfg = bundle["config"]
    stats = bundle["stats"]

    selected = cfg["recommended_model"] if model_name == "auto" else model_name
    if selected not in ("unet", "random_forest", "hist_gbdt", "ensemble"):
        raise ValueError(f"Unsupported model_name '{model_name}'.")

    cube = feature_bundle["cube"]  # (15, H, W)
    sar_valid = feature_bundle["sar_valid_mask"]
    opt_valid = feature_bundle["optical_valid_mask"]
    _, h, w = cube.shape

    t16 = prepare_model_tensor(cube, sar_valid, stats)

    def _run_unet() -> np.ndarray:
        xt = torch.from_numpy(t16[None, ...]).to(bundle["device"])
        xt_pad, orig_h, orig_w = _pad_to_multiple(xt, mult=16, min_size=32)
        with torch.no_grad():
            logits = bundle["unet"](xt_pad)
            probs = torch.sigmoid(logits).squeeze(0).squeeze(0)[:orig_h, :orig_w]
        return probs.cpu().numpy().astype(np.float32)

    def _run_tabular(clf: Any) -> np.ndarray:
        flat = t16.reshape(len(MODEL_CHANNEL_NAMES), -1).T
        return clf.predict_proba(flat)[:, 1].astype(np.float32).reshape(h, w)

    if selected == "unet":
        prob_map = _run_unet()
    elif selected == "random_forest":
        prob_map = _run_tabular(bundle["rf"])
    elif selected == "hist_gbdt":
        prob_map = _run_tabular(bundle["hgb"])
    else:
        u_p = _run_unet()
        r_p = _run_tabular(bundle["rf"])
        h_p = _run_tabular(bundle["hgb"])
        prob_map = (0.50 * u_p + 0.25 * r_p + 0.25 * h_p).astype(np.float32)

    threshold = float(cfg["thresholds"].get(selected, 0.5))
    # Never predict mangrove on optically masked/nodata pixels
    prob_masked = np.where(opt_valid, prob_map, np.nan).astype(np.float32)
    binary_mask = opt_valid & (prob_map >= threshold)

    return {
        "model_used": selected,
        "threshold": threshold,
        "probability_map": prob_masked,
        "binary_mask": binary_mask,
    }
