"""Binary segmentation/classification metrics and model evaluation helpers."""

from __future__ import annotations

from typing import Any

import numpy as np


def compute_binary_metrics(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    threshold: float = 0.5,
) -> dict[str, float | int]:
    """Compute Precision, Recall, F1-score, IoU (Jaccard), Accuracy, and Balanced Accuracy."""
    yt = y_true.astype(np.uint8).ravel()
    yp = (y_prob.ravel() >= threshold).astype(np.uint8)

    tp = int(np.sum((yt == 1) & (yp == 1)))
    fp = int(np.sum((yt == 0) & (yp == 1)))
    fn = int(np.sum((yt == 1) & (yp == 0)))
    tn = int(np.sum((yt == 0) & (yp == 0)))

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    iou = tp / (tp + fp + fn) if (tp + fp + fn) > 0 else 0.0
    accuracy = (tp + tn) / max(1, tp + fp + fn + tn)
    specificity = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    balanced_accuracy = 0.5 * (recall + specificity)

    return {
        "threshold": round(float(threshold), 3),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1_score": round(float(f1), 4),
        "iou": round(float(iou), 4),
        "accuracy": round(float(accuracy), 4),
        "balanced_accuracy": round(float(balanced_accuracy), 4),
        "support_positive": tp + fn,
        "support_negative": tn + fp,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def find_optimal_threshold(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    thresholds: np.ndarray | None = None,
) -> tuple[float, dict[str, float | int]]:
    """Select probability threshold on validation split maximizing F1-score."""
    if thresholds is None:
        thresholds = np.linspace(0.25, 0.75, 21)

    best_thr = 0.5
    best_metrics = compute_binary_metrics(y_true, y_prob, threshold=0.5)
    for thr in thresholds:
        m = compute_binary_metrics(y_true, y_prob, threshold=float(thr))
        if m["f1_score"] > best_metrics["f1_score"]:
            best_thr = float(thr)
            best_metrics = m
    return best_thr, best_metrics


def per_patch_metrics(
    patch_records: list[dict[str, Any]],
    probs_list: list[np.ndarray],
    threshold: float,
) -> list[dict[str, Any]]:
    """Evaluate predictions individually for each geographical patch."""
    results: list[dict[str, Any]] = []
    for rec, prob in zip(patch_records, probs_list):
        mask = rec["valid_mask"].astype(bool)
        yt = rec["label"][mask]
        yp = prob[mask]
        m = compute_binary_metrics(yt, yp, threshold=threshold)
        results.append(
            {
                "patch_id": rec["patch_id"],
                "region": rec["region"],
                "split": rec["split"],
                **m,
            }
        )
    return results
