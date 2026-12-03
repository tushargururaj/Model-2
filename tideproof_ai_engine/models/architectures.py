"""Model architectures and feature standardization helpers for mangrove mapping."""

from __future__ import annotations

from typing import Any

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier

from tideproof_ai_engine.config import FEATURE_NAMES


MODEL_CHANNEL_NAMES: tuple[str, ...] = tuple(FEATURE_NAMES) + ("sar_available",)


def compute_channel_stats(cubes: list[np.ndarray], valid_masks: list[np.ndarray]) -> dict[str, list[float]]:
    """Compute per-channel mean and std strictly across valid training pixels."""
    n_feat = len(FEATURE_NAMES)
    collected: list[list[np.ndarray]] = [[] for _ in range(n_feat)]

    for cube, mask in zip(cubes, valid_masks):
        m = mask.astype(bool)
        if not np.any(m):
            continue
        for c in range(n_feat):
            vals = cube[c][m]
            vals = vals[np.isfinite(vals)]
            if vals.size > 0:
                collected[c].append(vals)

    means: list[float] = []
    stds: list[float] = []
    for c in range(n_feat):
        if collected[c]:
            cat = np.concatenate(collected[c])
            mu = float(np.mean(cat))
            sd = float(np.std(cat))
            means.append(mu)
            stds.append(sd if sd > 1e-5 else 1.0)
        else:
            means.append(0.0)
            stds.append(1.0)

    return {"feature_names": list(FEATURE_NAMES), "means": means, "stds": stds}


def prepare_model_tensor(
    cube: np.ndarray,
    sar_valid_mask: np.ndarray,
    stats: dict[str, Any],
) -> np.ndarray:
    """Standardize (15, H, W) cube -> (16, H, W) tensor with explicit SAR-availability flag."""
    means = np.asarray(stats["means"], dtype=np.float32)[:, None, None]
    stds = np.asarray(stats["stds"], dtype=np.float32)[:, None, None]

    normed = (cube.astype(np.float32) - means) / stds
    normed = np.where(np.isfinite(normed), normed, 0.0)
    normed = np.clip(normed, -6.0, 6.0).astype(np.float32)

    sar_flag = sar_valid_mask.astype(np.float32)[None, :, :]
    return np.concatenate([normed, sar_flag], axis=0).astype(np.float32)


def extract_pixel_matrix(
    cube: np.ndarray,
    sar_valid_mask: np.ndarray,
    pixel_mask: np.ndarray,
    stats: dict[str, Any],
) -> np.ndarray:
    """Extract (N, 16) feature matrix for tabular models (RF / Gradient Boosting)."""
    tensor_16 = prepare_model_tensor(cube, sar_valid_mask, stats)
    m = pixel_mask.astype(bool)
    return tensor_16[:, m].T.astype(np.float32)


class DoubleConv(nn.Module):
    """Two 3x3 Conv-BatchNorm-ReLU layers."""

    def __init__(self, in_ch: int, out_ch: int, dropout: float = 0.0) -> None:
        super().__init__()
        layers: list[nn.Module] = [
            nn.Conv2d(in_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_ch, out_ch, kernel_size=3, padding=1, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU(inplace=True),
        ]
        if dropout > 0.0:
            layers.append(nn.Dropout2d(p=dropout))
        self.net = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


class MangroveUNet(nn.Module):
    """Lightweight 4-stage 2D U-Net for 10m multi-sensor mangrove segmentation."""

    def __init__(self, in_channels: int = len(MODEL_CHANNEL_NAMES), base_ch: int = 32) -> None:
        super().__init__()
        self.in_channels = in_channels
        self.base_ch = base_ch

        self.inc = DoubleConv(in_channels, base_ch)
        self.down1 = nn.Sequential(nn.MaxPool2d(2), DoubleConv(base_ch, base_ch * 2, dropout=0.05))
        self.down2 = nn.Sequential(nn.MaxPool2d(2), DoubleConv(base_ch * 2, base_ch * 4, dropout=0.1))
        self.down3 = nn.Sequential(nn.MaxPool2d(2), DoubleConv(base_ch * 4, base_ch * 8, dropout=0.15))

        self.up2 = nn.ConvTranspose2d(base_ch * 8, base_ch * 4, kernel_size=2, stride=2)
        self.conv2 = DoubleConv(base_ch * 8, base_ch * 4, dropout=0.1)

        self.up1 = nn.ConvTranspose2d(base_ch * 4, base_ch * 2, kernel_size=2, stride=2)
        self.conv1 = DoubleConv(base_ch * 4, base_ch * 2, dropout=0.05)

        self.up0 = nn.ConvTranspose2d(base_ch * 2, base_ch, kernel_size=2, stride=2)
        self.conv0 = DoubleConv(base_ch * 2, base_ch)

        self.outc = nn.Conv2d(base_ch, 1, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x1 = self.inc(x)
        x2 = self.down1(x1)
        x3 = self.down2(x2)
        x4 = self.down3(x3)

        u2 = self.up2(x4)
        if u2.shape[-2:] != x3.shape[-2:]:
            u2 = F.interpolate(u2, size=x3.shape[-2:], mode="bilinear", align_corners=False)
        d2 = self.conv2(torch.cat([u2, x3], dim=1))

        u1 = self.up1(d2)
        if u1.shape[-2:] != x2.shape[-2:]:
            u1 = F.interpolate(u1, size=x2.shape[-2:], mode="bilinear", align_corners=False)
        d1 = self.conv1(torch.cat([u1, x2], dim=1))

        u0 = self.up0(d1)
        if u0.shape[-2:] != x1.shape[-2:]:
            u0 = F.interpolate(u0, size=x1.shape[-2:], mode="bilinear", align_corners=False)
        d0 = self.conv0(torch.cat([u0, x1], dim=1))

        return self.outc(d0)


def build_random_forest(random_state: int = 42) -> RandomForestClassifier:
    """Create balanced Random Forest pixel classifier."""
    return RandomForestClassifier(
        n_estimators=200,
        max_depth=18,
        min_samples_leaf=8,
        max_features="sqrt",
        class_weight="balanced_subsample",
        n_jobs=-1,
        random_state=random_state,
    )


def build_hist_gbdt(random_state: int = 42) -> HistGradientBoostingClassifier:
    """Create balanced Histogram Gradient Boosted Decision Tree pixel classifier."""
    return HistGradientBoostingClassifier(
        max_iter=250,
        max_depth=8,
        learning_rate=0.06,
        min_samples_leaf=20,
        l2_regularization=1.0,
        class_weight="balanced",
        random_state=random_state,
    )
