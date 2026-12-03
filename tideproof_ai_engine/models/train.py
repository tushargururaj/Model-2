"""Train and benchmark U-Net, Random Forest, HistGradientBoosting, and Ensemble on real satellite patches."""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import torch
import torch.nn as nn

from tideproof_ai_engine.config import ARTIFACTS_DIR, DATA_DIR, DOCS_DIR, FEATURE_NAMES
from tideproof_ai_engine.models.architectures import (
    MODEL_CHANNEL_NAMES,
    MangroveUNet,
    build_hist_gbdt,
    build_random_forest,
    compute_channel_stats,
    extract_pixel_matrix,
    prepare_model_tensor,
)
from tideproof_ai_engine.models.evaluate import (
    compute_binary_metrics,
    find_optimal_threshold,
    per_patch_metrics,
)


def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def load_dataset_splits() -> dict[str, list[dict[str, Any]]]:
    manifest_path = DATA_DIR / "dataset_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"{manifest_path} not found. Run `python -m tideproof_ai_engine.dataset.prepare_dataset` first."
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    splits: dict[str, list[dict[str, Any]]] = {"train": [], "val": [], "test": []}

    for rec in manifest["patches"]:
        npz_path = DATA_DIR / rec["path"]
        arr = np.load(npz_path)
        splits[rec["split"]].append(
            {
                **rec,
                "features": arr["features"].astype(np.float32),
                "label": arr["label"].astype(np.uint8),
                "valid_mask": arr["valid_mask"].astype(bool),
                "sar_valid_mask": arr["sar_valid_mask"].astype(bool),
            }
        )
    return splits


def _masked_soft_dice_loss(logits: torch.Tensor, targets: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
    probs = torch.sigmoid(logits) * mask
    tgt = targets * mask
    intersection = (probs * tgt).sum()
    denom = probs.sum() + tgt.sum() + 1e-6
    return 1.0 - (2.0 * intersection + 1e-6) / denom


def _augment_tile(x: np.ndarray, y: np.ndarray, m: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """D4 dihedral geometric augmentation (90-deg rotations + flips)."""
    k = random.randint(0, 3)
    if k > 0:
        x = np.rot90(x, k=k, axes=(1, 2))
        y = np.rot90(y, k=k, axes=(0, 1))
        m = np.rot90(m, k=k, axes=(0, 1))
    if random.random() < 0.5:
        x = np.flip(x, axis=2)
        y = np.flip(y, axis=1)
        m = np.flip(m, axis=1)
    if random.random() < 0.5:
        x = np.flip(x, axis=1)
        y = np.flip(y, axis=0)
        m = np.flip(m, axis=0)
    return x.copy(), y.copy(), m.copy()


def _predict_unet_tiles(
    model: MangroveUNet,
    records: list[dict[str, Any]],
    stats: dict[str, Any],
    device: torch.device,
) -> list[np.ndarray]:
    model.eval()
    probs_out: list[np.ndarray] = []
    with torch.no_grad():
        for rec in records:
            x_np = prepare_model_tensor(rec["features"], rec["sar_valid_mask"], stats)
            xt = torch.from_numpy(x_np[None, ...]).to(device)
            logits = model(xt)
            probs = torch.sigmoid(logits).squeeze(0).squeeze(0).cpu().numpy().astype(np.float32)
            probs_out.append(probs)
    return probs_out


def _train_unet(
    splits: dict[str, list[dict[str, Any]]],
    stats: dict[str, Any],
    epochs: int = 80,
    lr: float = 1e-3,
    seed: int = 42,
) -> tuple[MangroveUNet, list[dict[str, Any]], float, dict[str, Any]]:
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = MangroveUNet(in_channels=len(MODEL_CHANNEL_NAMES), base_ch=32).to(device)

    train_recs = splits["train"]
    val_recs = splits["val"]

    # Positive pixel weight clipped for gradient stability
    pos_cnt = sum(int(np.sum((r["label"] == 1) & r["valid_mask"])) for r in train_recs)
    neg_cnt = sum(int(np.sum((r["label"] == 0) & r["valid_mask"])) for r in train_recs)
    pos_weight_val = float(np.clip(neg_cnt / max(1, pos_cnt), 0.5, 4.0))
    pos_weight = torch.tensor([pos_weight_val], dtype=torch.float32, device=device)

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=2e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    train_tensors = [prepare_model_tensor(r["features"], r["sar_valid_mask"], stats) for r in train_recs]

    best_val_iou = -1.0
    best_state: dict[str, torch.Tensor] | None = None
    best_epoch = 0
    history: list[dict[str, Any]] = []

    val_labels_flat = np.concatenate([r["label"][r["valid_mask"]] for r in val_recs])

    for epoch in range(1, epochs + 1):
        model.train()
        # Multiple passes of augmented crops/orientations per epoch for small spatial dataset stability
        indices = list(range(len(train_recs))) * 3
        random.shuffle(indices)
        epoch_losses: list[float] = []

        for idx in indices:
            rec = train_recs[idx]
            x_aug, y_aug, m_aug = _augment_tile(
                train_tensors[idx], rec["label"], rec["valid_mask"]
            )
            xb = torch.from_numpy(x_aug[None, ...]).to(device)
            yb = torch.from_numpy(y_aug.astype(np.float32)[None, None, ...]).to(device)
            mb = torch.from_numpy(m_aug.astype(np.float32)[None, None, ...]).to(device)

            if float(mb.sum()) < 10.0:
                continue

            optimizer.zero_grad()
            logits = model(xb)
            bce_map = nn.functional.binary_cross_entropy_with_logits(
                logits, yb, pos_weight=pos_weight, reduction="none"
            )
            bce_loss = (bce_map * mb).sum() / (mb.sum() + 1e-6)
            dice_loss = _masked_soft_dice_loss(logits, yb, mb)
            loss = 0.6 * bce_loss + 0.4 * dice_loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()
            epoch_losses.append(float(loss.item()))

        scheduler.step()

        val_probs_tiles = _predict_unet_tiles(model, val_recs, stats, device)
        val_probs_flat = np.concatenate([p[r["valid_mask"]] for p, r in zip(val_probs_tiles, val_recs)])
        val_m = compute_binary_metrics(val_labels_flat, val_probs_flat, threshold=0.5)

        rec_ep = {
            "epoch": epoch,
            "train_loss": round(float(np.mean(epoch_losses)), 4),
            "val_f1_05": val_m["f1_score"],
            "val_iou_05": val_m["iou"],
        }
        history.append(rec_ep)

        if val_m["iou"] > best_val_iou:
            best_val_iou = float(val_m["iou"])
            best_epoch = epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
        model.to(device)

    val_probs_tiles = _predict_unet_tiles(model, val_recs, stats, device)
    val_probs_flat = np.concatenate([p[r["valid_mask"]] for p, r in zip(val_probs_tiles, val_recs)])
    best_thr, best_val_metrics = find_optimal_threshold(val_labels_flat, val_probs_flat)

    meta = {
        "device": str(device),
        "epochs": epochs,
        "best_epoch": best_epoch,
        "pos_weight": round(pos_weight_val, 3),
        "selected_threshold": round(best_thr, 3),
        "best_val_metrics": best_val_metrics,
        "seed": seed,
    }
    return model, history, best_thr, meta


def _gather_tabular_samples(
    records: list[dict[str, Any]],
    stats: dict[str, Any],
    max_samples: int | None = None,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    xs, ys = [], []
    for r in records:
        x_m = extract_pixel_matrix(r["features"], r["sar_valid_mask"], r["valid_mask"], stats)
        y_v = r["label"][r["valid_mask"]]
        xs.append(x_m)
        ys.append(y_v)
    X = np.concatenate(xs, axis=0)
    y = np.concatenate(ys, axis=0)
    if max_samples is not None and len(y) > max_samples:
        rng = np.random.default_rng(seed)
        sel = rng.choice(len(y), size=max_samples, replace=False)
        X = X[sel]
        y = y[sel]
    return X, y


def _predict_tabular_tiles(
    clf: Any,
    records: list[dict[str, Any]],
    stats: dict[str, Any],
) -> list[np.ndarray]:
    out: list[np.ndarray] = []
    for r in records:
        h, w = r["label"].shape
        t16 = prepare_model_tensor(r["features"], r["sar_valid_mask"], stats)
        flat = t16.reshape(len(MODEL_CHANNEL_NAMES), -1).T
        prob = clf.predict_proba(flat)[:, 1].astype(np.float32).reshape(h, w)
        out.append(prob)
    return out


def _generate_evaluation_report(metrics_payload: dict[str, Any]) -> str:
    cfg = metrics_payload["training_config"]
    models = metrics_payload["models"]
    winner = metrics_payload["recommended_model"]

    lines = [
        "# TideProof Independent AI/ML Engine — Model Evaluation Report",
        "",
        f"- **Generated (UTC):** `{metrics_payload['evaluated_at_utc']}`",
        f"- **Label Reference:** `ESA WorldCover 2021 v200 (class 95 = Mangroves)`",
        f"- **Optical Input:** `Sentinel-2 L2A (8 bands + NDVI, MNDWI, NDWI, EVI) via Element84 EarthSearch COGs`",
        f"- **Radar Input:** `Sentinel-1 RTC (VV dB, VH dB, VH-VV ratio + availability flag) via Microsoft Planetary Computer`",
        f"- **Selected Primary Model:** `{winner}` (selected strictly by Validation IoU)",
        "",
        "## 1. Geographically Disjoint Dataset Splits",
        "",
        "| Split | Regions | Patches | Valid Clear Pixels | Mangrove Pixels | Non-Mangrove Pixels |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for split_name, s in metrics_payload["dataset_splits"].items():
        lines.append(
            f"| {split_name} | {', '.join(s['regions'])} | {s['patches']} | "
            f"{s['valid_pixels']:,} | {s['mangrove_pixels']:,} | {s['non_mangrove_pixels']:,} |"
        )

    lines += [
        "",
        "## 2. Model Comparison on Geographically Independent Test Set (Pichavaram & Muthupet, Tamil Nadu)",
        "",
        "| Model | Val Threshold | Precision | Recall | F1-Score | IoU | Accuracy | Balanced Acc |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mname, mdata in models.items():
        t = mdata["splits"]["test"]
        lines.append(
            f"| **{mname}** | {mdata['threshold']:.3f} | {t['precision']:.4f} | {t['recall']:.4f} | "
            f"{t['f1_score']:.4f} | {t['iou']:.4f} | {t['accuracy']:.4f} | {t['balanced_accuracy']:.4f} |"
        )

    lines += [
        "",
        "## 3. Validation vs Test Breakdown",
        "",
        "| Model | Val F1 | Val IoU | Test F1 | Test IoU |",
        "|---|---:|---:|---:|---:|",
    ]
    for mname, mdata in models.items():
        v = mdata["splits"]["val"]
        t = mdata["splits"]["test"]
        lines.append(
            f"| {mname} | {v['f1_score']:.4f} | {v['iou']:.4f} | {t['f1_score']:.4f} | {t['iou']:.4f} |"
        )

    lines += [
        "",
        f"## 4. Per-Patch Geographically Independent Test Breakdown (`{winner}`)",
        "",
        "| Patch ID | Region | Precision | Recall | F1-Score | IoU | Mangrove Pixels |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for p in models[winner]["test_per_patch"]:
        lines.append(
            f"| `{p['patch_id']}` | {p['region']} | {p['precision']:.4f} | {p['recall']:.4f} | "
            f"{p['f1_score']:.4f} | {p['iou']:.4f} | {p['support_positive']:,} |"
        )

    lines += [
        "",
        "## 5. Training Configuration & Compute",
        "",
        f"- **Compute Device:** `{cfg['unet']['device']}`",
        f"- **U-Net Best Epoch:** `{cfg['unet']['best_epoch']} / {cfg['unet']['epochs']}` (pos_weight={cfg['unet']['pos_weight']})",
        f"- **Random Forest:** `200 trees, max_depth=18, balanced_subsample, 100k stratified/sampled train pixels`",
        f"- **HistGradientBoosting:** `250 iterations, max_depth=8, lr=0.06, balanced class weight`",
        "",
        "## 6. Known Limitations & Scientific Uncertainty",
        "",
        "1. **Weak Label Reference Limitations:** ESA WorldCover 2021 (10m) has documented omission errors on narrow riverine fringes and young (<3 yr) sparse mangrove saplings whose canopy looks optically similar to mudflats or saltmarsh.",
        "2. **Geographic Domain Shift:** Training deltas (Sundarbans, Bhitarkanika, Godavari) differ in tidal turbidity, salinity, and surrounding aquaculture/agriculture from Tamil Nadu (Pichavaram, Muthupet) and Southeast Asia (Matang, Krabi).",
        "3. **Spectral Ambiguity:** Terrestrial coastal casuarina/prosopis plantations and flooded paddy fields can exhibit high NDVI+water adjacency; Sentinel-1 VH/VV cross-polarization helps separate woody canopy structure from smooth floodwater.",
        "4. **Cloud Obstruction:** Dense monsoon cloud cover leaves gaps even in multi-scene Sentinel-2 composites; predictions drop confidence proportionally to missing clear optical fraction.",
        "5. **Soil Carbon Non-Observability:** Neither Sentinel-2 nor Sentinel-1 directly measures sediment organic carbon; carbon calculations require explicit Tier-1 uncertainty bounds or plot sediment cores.",
    ]
    return "\n".join(lines) + "\n"


def train_and_evaluate_all(seed: int = 42, unet_epochs: int = 80) -> dict[str, Any]:
    set_seed(seed)
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    splits = load_dataset_splits()
    stats = compute_channel_stats(
        [r["features"] for r in splits["train"]],
        [r["valid_mask"] for r in splits["train"]],
    )
    (ARTIFACTS_DIR / "normalization_stats.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8"
    )

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[TRAIN] Computing U-Net on device={device} ({unet_epochs} epochs)...")
    unet_model, unet_hist, unet_thr, unet_meta = _train_unet(
        splits, stats, epochs=unet_epochs, lr=1e-3, seed=seed
    )
    torch.save(
        {
            "model_state_dict": unet_model.state_dict(),
            "in_channels": len(MODEL_CHANNEL_NAMES),
            "base_ch": 32,
            "threshold": unet_thr,
            "feature_names": list(FEATURE_NAMES),
        },
        ARTIFACTS_DIR / "mangrove_unet.pt",
    )

    # Pixel-level tabular training set (up to 120,000 pixels across all Train regions)
    print("[TRAIN] Preparing pixel samples for Random Forest and HistGradientBoosting...")
    X_train, y_train = _gather_tabular_samples(splits["train"], stats, max_samples=120_000, seed=seed)

    print("[TRAIN] Fitting RandomForestClassifier...")
    rf_clf = build_random_forest(random_state=seed)
    rf_clf.fit(X_train, y_train)
    joblib.dump(rf_clf, ARTIFACTS_DIR / "mangrove_rf.joblib", compress=3)

    print("[TRAIN] Fitting HistGradientBoostingClassifier...")
    hgb_clf = build_hist_gbdt(random_state=seed)
    hgb_clf.fit(X_train, y_train)
    joblib.dump(hgb_clf, ARTIFACTS_DIR / "mangrove_hgbdt.joblib", compress=3)

    # Predict probabilities across train, val, test for every model
    preds: dict[str, dict[str, list[np.ndarray]]] = {
        "unet": {},
        "random_forest": {},
        "hist_gbdt": {},
        "ensemble": {},
    }
    for sp_name, recs in splits.items():
        preds["unet"][sp_name] = _predict_unet_tiles(unet_model, recs, stats, device)
        preds["random_forest"][sp_name] = _predict_tabular_tiles(rf_clf, recs, stats)
        preds["hist_gbdt"][sp_name] = _predict_tabular_tiles(hgb_clf, recs, stats)
        preds["ensemble"][sp_name] = [
            (0.50 * u + 0.25 * rf + 0.25 * hb).astype(np.float32)
            for u, rf, hb in zip(
                preds["unet"][sp_name],
                preds["random_forest"][sp_name],
                preds["hist_gbdt"][sp_name],
            )
        ]

    # Select threshold strictly on Val and score Train/Val/Test cleanly
    model_results: dict[str, Any] = {}
    for mname in ("unet", "random_forest", "hist_gbdt", "ensemble"):
        val_y = np.concatenate([r["label"][r["valid_mask"]] for r in splits["val"]])
        val_p = np.concatenate([p[r["valid_mask"]] for p, r in zip(preds[mname]["val"], splits["val"])])
        thr, _ = find_optimal_threshold(val_y, val_p)

        split_scores: dict[str, Any] = {}
        for sp_name, recs in splits.items():
            sy = np.concatenate([r["label"][r["valid_mask"]] for r in recs])
            sp_probs = np.concatenate([p[r["valid_mask"]] for p, r in zip(preds[mname][sp_name], recs)])
            split_scores[sp_name] = compute_binary_metrics(sy, sp_probs, threshold=thr)

        test_patch_scores = per_patch_metrics(splits["test"], preds[mname]["test"], threshold=thr)
        model_results[mname] = {
            "threshold": round(float(thr), 3),
            "splits": split_scores,
            "test_per_patch": test_patch_scores,
        }

    # Winner strictly by Validation IoU
    recommended = max(
        model_results.keys(),
        key=lambda m: model_results[m]["splits"]["val"]["iou"],
    )

    dataset_splits_summary = {}
    for sp_name, recs in splits.items():
        valid_px = sum(int(np.sum(r["valid_mask"])) for r in recs)
        pos_px = sum(int(np.sum((r["label"] == 1) & r["valid_mask"])) for r in recs)
        dataset_splits_summary[sp_name] = {
            "patches": len(recs),
            "regions": sorted({r["region"] for r in recs}),
            "valid_pixels": valid_px,
            "mangrove_pixels": pos_px,
            "non_mangrove_pixels": valid_px - pos_px,
        }

    training_config = {
        "seed": seed,
        "channels": list(MODEL_CHANNEL_NAMES),
        "recommended_model": recommended,
        "thresholds": {m: model_results[m]["threshold"] for m in model_results},
        "unet": unet_meta,
        "tabular_train_samples": int(len(y_train)),
    }
    (ARTIFACTS_DIR / "training_config.json").write_text(
        json.dumps(training_config, indent=2), encoding="utf-8"
    )

    metrics_payload = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "recommended_model": recommended,
        "dataset_splits": dataset_splits_summary,
        "training_config": training_config,
        "models": model_results,
        "unet_history_tail": unet_hist[-5:],
    }
    (ARTIFACTS_DIR / "metrics.json").write_text(
        json.dumps(metrics_payload, indent=2), encoding="utf-8"
    )

    report_md = _generate_evaluation_report(metrics_payload)
    (DOCS_DIR / "MODEL_EVALUATION_REPORT.md").write_text(report_md, encoding="utf-8")

    return metrics_payload


if __name__ == "__main__":
    res = train_and_evaluate_all(seed=42, unet_epochs=80)
    print(f"\n=== RECOMMENDED MODEL: {res['recommended_model']} ===")
    for m, d in res["models"].items():
        t = d["splits"]["test"]
        v = d["splits"]["val"]
        print(
            f"  {m:14s} | val_iou={v['iou']:.4f} val_f1={v['f1_score']:.4f} | "
            f"test_prec={t['precision']:.4f} test_rec={t['recall']:.4f} test_f1={t['f1_score']:.4f} test_iou={t['iou']:.4f}"
        )
