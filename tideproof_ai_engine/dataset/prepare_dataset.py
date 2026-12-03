"""Fetch and cache geographically disjoint Sentinel-2 L2A + Sentinel-1 RTC + ESA WorldCover 2021 tiles."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from shapely.geometry import box

from tideproof_ai_engine.config import DATA_DIR, FEATURE_NAMES, TARGET_RESOLUTION_M
from tideproof_ai_engine.satellite.features import build_feature_cube
from tideproof_ai_engine.satellite.preprocess import (
    build_patch_grid,
    composite_sentinel1_scenes,
    composite_sentinel2_scenes,
    load_esa_worldcover_mask,
    load_sentinel1_rtc_scene,
    load_sentinel2_scene,
)
from tideproof_ai_engine.satellite.stac_client import (
    search_esa_worldcover,
    search_sentinel1_rtc,
    search_sentinel2_l2a,
)


@dataclass(frozen=True)
class PatchSpec:
    patch_id: str
    split: str  # "train" | "val" | "test"
    region: str
    lon: float
    lat: float


PATCH_SPECS: tuple[PatchSpec, ...] = (
    # Train: Eastern Indian & Sundarbans deltas (diverse mangrove + cropland + water + aquaculture)
    PatchSpec("sundarbans_01", "train", "Sundarbans", 88.85, 21.85),
    PatchSpec("sundarbans_02", "train", "Sundarbans", 89.05, 21.95),
    PatchSpec("sundarbans_03_fringe", "train", "Sundarbans", 88.78, 22.12),
    PatchSpec("sundarbans_04_inland", "train", "Sundarbans-Agri", 88.68, 22.18),
    PatchSpec("bhitarkanika_01", "train", "Bhitarkanika", 86.88, 20.72),
    PatchSpec("bhitarkanika_02_fringe", "train", "Bhitarkanika", 86.94, 20.68),
    PatchSpec("godavari_01", "train", "Godavari-Coringa", 82.32, 16.82),
    PatchSpec("godavari_02_fringe", "train", "Godavari-Coringa", 82.22, 16.75),
    # Validation: Southeast Asian estuarine deltas (geographically separated)
    PatchSpec("matang_01", "val", "Matang-Malaysia", 100.62, 4.82),
    PatchSpec("matang_02_fringe", "val", "Matang-Malaysia", 100.68, 4.82),
    PatchSpec("krabi_01", "val", "Krabi-Thailand", 98.92, 8.05),
    # Geographically Independent Test: Southern India deltas (Tamil Nadu)
    PatchSpec("pichavaram_01", "test", "Pichavaram-TN", 79.78, 11.43),
    PatchSpec("pichavaram_02_inland", "test", "Pichavaram-Agri", 79.72, 11.42),
    PatchSpec("muthupet_01", "test", "Muthupet-TN", 79.53, 10.33),
    PatchSpec("muthupet_02_fringe", "test", "Muthupet-TN", 79.48, 10.36),
)


def _patch_bbox_wgs84(lon: float, lat: float, deg_half: float = 0.012) -> dict[str, Any]:
    return box(lon - deg_half, lat - deg_half, lon + deg_half, lat + deg_half).__geo_interface__


def build_patch_sample(spec: PatchSpec, patch_size: int = 128) -> dict[str, Any]:
    """Download, align, cloud-mask, and label a single real 128x128 10m patch."""
    grid = build_patch_grid(spec.lon, spec.lat, patch_size=patch_size, resolution_m=TARGET_RESOLUTION_M)
    geom_wgs84 = _patch_bbox_wgs84(spec.lon, spec.lat)

    # Match 2021 ESA WorldCover epoch with 2021 dry-season Sentinel-2 scenes, fallback full year
    s2_items = search_sentinel2_l2a(geom_wgs84, "2021-01-01", "2021-05-31", max_cloud_cover_pct=25.0, limit=5)
    if len(s2_items) < 2:
        s2_items = search_sentinel2_l2a(geom_wgs84, "2021-01-01", "2021-12-31", max_cloud_cover_pct=35.0, limit=6)
    if not s2_items:
        raise RuntimeError(f"No Sentinel-2 L2A imagery found for patch {spec.patch_id}")

    s2_scenes = []
    for item in s2_items[:3]:
        scene = load_sentinel2_scene(item, grid)
        if scene["quality"]["aoi_clear_fraction"] > 0.25:
            s2_scenes.append(scene)
        # If first clear-sky scene already covers >=90% of patch cleanly, 1-2 scenes suffice
        if len(s2_scenes) >= 1 and s2_scenes[0]["quality"]["aoi_clear_fraction"] >= 0.92:
            break
        if len(s2_scenes) >= 2 and sum(s["quality"]["aoi_clear_fraction"] for s in s2_scenes) >= 1.5:
            break
    if not s2_scenes:
        # Keep the cleanest available scene if all had heavy partial cloud
        s2_scenes = [load_sentinel2_scene(s2_items[0], grid)]

    s2_comp = composite_sentinel2_scenes(s2_scenes, grid)

    s1_items = search_sentinel1_rtc(geom_wgs84, "2021-01-01", "2021-06-30", limit=2)
    s1_comp = None
    if s1_items:
        s1_scenes = [load_sentinel1_rtc_scene(item, grid) for item in s1_items[:1]]
        s1_comp = composite_sentinel1_scenes(s1_scenes, grid)

    wc_items = search_esa_worldcover(geom_wgs84, year=2021)
    if not wc_items:
        raise RuntimeError(f"No ESA WorldCover 2021 tile found for patch {spec.patch_id}")
    wc_data = load_esa_worldcover_mask(wc_items, grid)

    feature_bundle = build_feature_cube(s2_comp, s1_comp)
    valid_mask = feature_bundle["optical_valid_mask"] & (wc_data["classes"] > 0)

    out_dir = DATA_DIR / "patches" / spec.split
    out_dir.mkdir(parents=True, exist_ok=True)
    npz_path = out_dir / f"{spec.patch_id}.npz"

    np.savez_compressed(
        npz_path,
        features=feature_bundle["cube"].astype(np.float32),  # (15, H, W)
        label=wc_data["mangrove_mask"].astype(np.uint8),     # (H, W) binary 0/1
        worldcover_class=wc_data["classes"].astype(np.uint8),
        valid_mask=valid_mask.astype(np.uint8),
        sar_valid_mask=feature_bundle["sar_valid_mask"].astype(np.uint8),
    )

    valid_px = int(np.sum(valid_mask))
    pos_px = int(np.sum((wc_data["mangrove_mask"] == 1) & valid_mask))
    return {
        "patch_id": spec.patch_id,
        "split": spec.split,
        "region": spec.region,
        "lon": spec.lon,
        "lat": spec.lat,
        "epsg": grid.epsg,
        "path": str(npz_path.relative_to(DATA_DIR)),
        "shape": [int(v) for v in feature_bundle["cube"].shape],
        "valid_pixels": valid_px,
        "mangrove_pixels": pos_px,
        "mangrove_fraction": round(pos_px / max(1, valid_px), 4),
        "sar_valid_pixels": int(np.sum(feature_bundle["sar_valid_mask"])),
        "s2_scene_ids": s2_comp["scene_ids"],
        "s2_dates": s2_comp["acquisition_dates"],
        "s1_scene_ids": s1_comp["scene_ids"] if s1_comp else [],
        "worldcover_ids": wc_data["source_ids"],
    }


def _write_manifest(records: list[dict[str, Any]], patch_size: int, manifest_path: Path) -> dict[str, Any]:
    split_summary: dict[str, dict[str, int]] = {}
    for split in ("train", "val", "test"):
        sub = [r for r in records if r["split"] == split]
        split_summary[split] = {
            "patches": len(sub),
            "valid_pixels": sum(r["valid_pixels"] for r in sub),
            "mangrove_pixels": sum(r["mangrove_pixels"] for r in sub),
        }

    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "label_source": "ESA WorldCover 2021 v200 (class 95 = Mangroves)",
        "optical_source": "Sentinel-2 L2A COGs via Element84 EarthSearch (2021 clear-sky composites)",
        "sar_source": "Sentinel-1 RTC VV/VH via Microsoft Planetary Computer (2021)",
        "feature_names": list(FEATURE_NAMES),
        "patch_size_px": patch_size,
        "resolution_m": TARGET_RESOLUTION_M,
        "split_summary": split_summary,
        "patches": records,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def prepare_all_patches(patch_size: int = 128, force: bool = False) -> dict[str, Any]:
    """Build or load cached multi-region dataset and checkpoint dataset_manifest.json per patch."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = DATA_DIR / "dataset_manifest.json"

    by_id: dict[str, dict[str, Any]] = {}
    if manifest_path.exists() and not force:
        prev = json.loads(manifest_path.read_text(encoding="utf-8"))
        by_id = {r["patch_id"]: r for r in prev.get("patches", [])}

    manifest: dict[str, Any] = {}
    for spec in PATCH_SPECS:
        npz_path = DATA_DIR / "patches" / spec.split / f"{spec.patch_id}.npz"
        if npz_path.exists() and (spec.patch_id in by_id) and not force:
            print(f"[SKIP] {spec.split}/{spec.patch_id} already cached", flush=True)
            continue
        print(f"[FETCH] {spec.split}/{spec.patch_id} ({spec.region} @ {spec.lon}, {spec.lat})...", flush=True)
        rec = build_patch_sample(spec, patch_size=patch_size)
        print(
            f"   -> valid={rec['valid_pixels']}, mangrove={rec['mangrove_pixels']} "
            f"({rec['mangrove_fraction']*100:.1f}%), sar={rec['sar_valid_pixels']}, s2={len(rec['s2_scene_ids'])}",
            flush=True,
        )
        by_id[spec.patch_id] = rec
        ordered = [by_id[s.patch_id] for s in PATCH_SPECS if s.patch_id in by_id]
        manifest = _write_manifest(ordered, patch_size, manifest_path)

    if not manifest and manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return manifest


if __name__ == "__main__":
    summary = prepare_all_patches(patch_size=128, force=False)
    print("\n=== DATASET SUMMARY ===")
    print(json.dumps(summary["split_summary"], indent=2))
