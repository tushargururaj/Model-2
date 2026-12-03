"""Geospatial preprocessing, UTM grid construction, COG windowing, and cloud masking."""

from __future__ import annotations

import math
import os
import time
from dataclasses import dataclass
from typing import Any

# Configure GDAL/VSICurl once at module import time to avoid per-thread rasterio.Env locks on Windows
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff,.TIF,.TIFF")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "3")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "30")
os.environ.setdefault("GDAL_HTTP_CONNECTTIMEOUT", "15")

import numpy as np
import pyproj
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import Affine
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shapely_transform

from tideproof_ai_engine.config import (
    S2_BANDS,
    S2_CLEAR_SCL_CLASSES,
    S2_CLOUD_MASK_CLASSES,
    TARGET_RESOLUTION_M,
    WORLDCOVER_MANGROVE_CLASS,
)
from tideproof_ai_engine.satellite.stac_client import sign_pc_href


@dataclass
class TargetGrid:
    """Aligned local metric UTM raster grid for a polygon AOI or training patch."""

    epsg: int
    crs: rasterio.CRS
    transform: Affine
    width: int
    height: int
    resolution_m: float
    bounds_utm: tuple[float, float, float, float]
    aoi_mask: np.ndarray  # shape (height, width), bool
    polygon_area_m2: float
    pixel_area_m2: float


def parse_and_validate_aoi(geojson: dict[str, Any]) -> BaseGeometry:
    """Parse and strictly validate a GeoJSON Polygon/MultiPolygon or Feature in EPSG:4326."""
    if not isinstance(geojson, dict):
        raise ValueError("GeoJSON input must be a JSON object.")

    gtype = geojson.get("type")
    if gtype == "Feature":
        geom_obj = geojson.get("geometry")
        if not isinstance(geom_obj, dict):
            raise ValueError("GeoJSON Feature must contain a valid 'geometry' object.")
    elif gtype in ("Polygon", "MultiPolygon"):
        geom_obj = geojson
    elif gtype == "FeatureCollection":
        features = geojson.get("features") or []
        if len(features) != 1 or not isinstance(features[0], dict):
            raise ValueError("FeatureCollection must contain exactly one Polygon feature.")
        geom_obj = features[0].get("geometry")
    else:
        raise ValueError(f"Unsupported GeoJSON type '{gtype}'. Expected Polygon, MultiPolygon, or Feature.")

    if not isinstance(geom_obj, dict) or "coordinates" not in geom_obj:
        raise ValueError("GeoJSON geometry must contain 'coordinates'.")

    try:
        geom = shape(geom_obj)
    except Exception as exc:
        raise ValueError(f"Invalid GeoJSON coordinates: {exc}") from exc

    if geom.is_empty:
        raise ValueError("GeoJSON geometry is empty.")
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"Geometry must be Polygon or MultiPolygon, got '{geom.geom_type}'.")
    if not geom.is_valid:
        raise ValueError("GeoJSON geometry is topologically invalid (e.g. self-intersecting).")

    minx, miny, maxx, maxy = geom.bounds
    if not (-180.0 <= minx <= 180.0 and -180.0 <= maxx <= 180.0):
        raise ValueError(f"Longitude bounds out of range [-180, 180]: ({minx}, {maxx}).")
    if not (-90.0 <= miny <= 90.0 and -90.0 <= maxy <= 90.0):
        raise ValueError(f"Latitude bounds out of range [-90, 90]: ({miny}, {maxy}).")

    utm_epsg = get_utm_epsg(geom)
    geom_utm = project_geometry(geom, 4326, utm_epsg)
    if geom_utm.area <= 0.0:
        raise ValueError("GeoJSON geometry has zero area.")

    return geom


def get_utm_epsg(geom_wgs84: BaseGeometry) -> int:
    """Return the local WGS84 UTM EPSG code for the geometry centroid."""
    centroid = geom_wgs84.centroid
    lon = float(centroid.x)
    lat = float(centroid.y)
    zone = max(1, min(60, int(math.floor((lon + 180.0) / 6.0)) + 1))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


def project_geometry(geom: BaseGeometry, src_epsg: int, dst_epsg: int) -> BaseGeometry:
    """Reproject a shapely geometry between EPSG codes with always_xy=True."""
    transformer = pyproj.Transformer.from_crs(
        f"EPSG:{src_epsg}", f"EPSG:{dst_epsg}", always_xy=True
    )
    return shapely_transform(transformer.transform, geom)


def build_target_grid(
    geom_wgs84: BaseGeometry,
    resolution_m: float = TARGET_RESOLUTION_M,
    pad_pixels: int = 2,
    max_dim_pixels: int = 1024,
) -> TargetGrid:
    """Build an aligned UTM grid and rasterized polygon mask for a GeoJSON AOI."""
    epsg = get_utm_epsg(geom_wgs84)
    geom_utm = project_geometry(geom_wgs84, 4326, epsg)
    minx, miny, maxx, maxy = geom_utm.bounds

    # Snap extent outward to clean metric multiples
    snap_minx = math.floor(minx / resolution_m) * resolution_m - pad_pixels * resolution_m
    snap_miny = math.floor(miny / resolution_m) * resolution_m - pad_pixels * resolution_m
    snap_maxx = math.ceil(maxx / resolution_m) * resolution_m + pad_pixels * resolution_m
    snap_maxy = math.ceil(maxy / resolution_m) * resolution_m + pad_pixels * resolution_m

    width = max(1, int(round((snap_maxx - snap_minx) / resolution_m)))
    height = max(1, int(round((snap_maxy - snap_miny) / resolution_m)))

    if width > max_dim_pixels or height > max_dim_pixels:
        raise ValueError(
            f"AOI raster grid ({width}x{height} pixels at {resolution_m}m) exceeds maximum {max_dim_pixels}x{max_dim_pixels}. "
            "Please supply a smaller plot polygon (< ~100 km2)."
        )

    transform = Affine.translation(snap_minx, snap_maxy) @ Affine.scale(resolution_m, -resolution_m)
    crs = rasterio.CRS.from_epsg(epsg)

    aoi_mask = geometry_mask(
        [geom_utm],
        out_shape=(height, width),
        transform=transform,
        invert=True,
        all_touched=False,
    )
    if not np.any(aoi_mask):
        # Fallback for very narrow/sub-pixel slivers so at least intersecting pixels are included
        aoi_mask = geometry_mask(
            [geom_utm],
            out_shape=(height, width),
            transform=transform,
            invert=True,
            all_touched=True,
        )

    return TargetGrid(
        epsg=epsg,
        crs=crs,
        transform=transform,
        width=width,
        height=height,
        resolution_m=resolution_m,
        bounds_utm=(snap_minx, snap_miny, snap_maxx, snap_maxy),
        aoi_mask=aoi_mask.astype(bool),
        polygon_area_m2=float(geom_utm.area),
        pixel_area_m2=float(resolution_m * resolution_m),
    )


def build_patch_grid(
    center_lon: float,
    center_lat: float,
    patch_size: int = 128,
    resolution_m: float = TARGET_RESOLUTION_M,
) -> TargetGrid:
    """Build a square metric UTM grid centered on a coastal coordinate for training tiles."""
    transformer = pyproj.Transformer.from_crs("EPSG:4326", f"EPSG:{get_utm_epsg_from_lonlat(center_lon, center_lat)}", always_xy=True)
    epsg = get_utm_epsg_from_lonlat(center_lon, center_lat)
    cx, cy = transformer.transform(center_lon, center_lat)
    half = (patch_size * resolution_m) / 2.0
    minx = math.floor((cx - half) / resolution_m) * resolution_m
    maxy = math.ceil((cy + half) / resolution_m) * resolution_m
    maxx = minx + patch_size * resolution_m
    miny = maxy - patch_size * resolution_m

    transform = Affine.translation(minx, maxy) @ Affine.scale(resolution_m, -resolution_m)
    aoi_mask = np.ones((patch_size, patch_size), dtype=bool)
    return TargetGrid(
        epsg=epsg,
        crs=rasterio.CRS.from_epsg(epsg),
        transform=transform,
        width=patch_size,
        height=patch_size,
        resolution_m=resolution_m,
        bounds_utm=(minx, miny, maxx, maxy),
        aoi_mask=aoi_mask,
        polygon_area_m2=float((patch_size * resolution_m) ** 2),
        pixel_area_m2=float(resolution_m * resolution_m),
    )


def get_utm_epsg_from_lonlat(lon: float, lat: float) -> int:
    zone = max(1, min(60, int(math.floor((lon + 180.0) / 6.0)) + 1))
    return (32600 + zone) if lat >= 0.0 else (32700 + zone)


def _read_cog_to_grid(
    href: str,
    target_grid: TargetGrid,
    resampling: Resampling,
    dst_dtype: np.dtype | type = np.float32,
    fill_value: float = np.nan,
) -> tuple[np.ndarray, float | None]:
    """Read a windowed region from a remote COG and reproject onto target_grid."""
    dst = np.full((target_grid.height, target_grid.width), fill_value, dtype=dst_dtype)
    last_err: Exception | None = None
    for attempt in range(1, 4):
        try:
            with rasterio.open(href) as src:
                src_bounds = transform_bounds(
                    target_grid.crs, src.crs, *target_grid.bounds_utm, densify_pts=21
                )
                win = from_bounds(*src_bounds, transform=src.transform)
                col_off = max(0, int(math.floor(win.col_off)) - 2)
                row_off = max(0, int(math.floor(win.row_off)) - 2)
                col_end = min(src.width, int(math.ceil(win.col_off + win.width)) + 2)
                row_end = min(src.height, int(math.ceil(win.row_off + win.height)) + 2)

                if col_end <= col_off or row_end <= row_off:
                    return dst, src.nodata

                clipped_win = Window(col_off, row_off, col_end - col_off, row_end - row_off)
                src_arr = src.read(1, window=clipped_win)
                src_transform = src.window_transform(clipped_win)
                src_nodata = src.nodata

                reproject(
                    source=src_arr,
                    destination=dst,
                    src_transform=src_transform,
                    src_crs=src.crs,
                    src_nodata=src_nodata,
                    dst_transform=target_grid.transform,
                    dst_crs=target_grid.crs,
                    dst_nodata=fill_value,
                    resampling=resampling,
                )
                return dst, src_nodata
        except rasterio.errors.RasterioIOError as exc:
            last_err = exc
            if attempt < 3:
                time.sleep(2.0 * attempt)
    raise last_err  # type: ignore[misc]


def load_sentinel2_scene(
    item: dict[str, Any],
    target_grid: TargetGrid,
    bands: tuple[str, ...] = S2_BANDS,
) -> dict[str, Any]:
    """Fetch, scale, reproject, and cloud-mask one Sentinel-2 L2A STAC item onto target_grid."""
    assets = item.get("assets", {})
    scaled_bands: dict[str, np.ndarray] = {}

    # Read SCL first for cloud masking (integer classes -> nearest neighbor)
    scl_asset = assets.get("scl")
    if scl_asset and scl_asset.get("href"):
        scl_raw, _ = _read_cog_to_grid(
            scl_asset["href"],
            target_grid,
            Resampling.nearest,
            dst_dtype=np.float32,
            fill_value=0.0,
        )
        scl = np.rint(np.nan_to_num(scl_raw, nan=0.0)).astype(np.uint8)
    else:
        scl = np.zeros((target_grid.height, target_grid.width), dtype=np.uint8)

    def _load_one_band(band_name: str) -> tuple[str, np.ndarray]:
        asset = assets.get(band_name)
        if not asset or not asset.get("href"):
            return band_name, np.full(
                (target_grid.height, target_grid.width), np.nan, dtype=np.float32
            )

        rb_meta = (asset.get("raster:bands") or [{}])[0]
        scale = float(rb_meta.get("scale", 0.0001))
        offset = float(rb_meta.get("offset", 0.0))

        # Read as float32 via bilinear warp on raw DN values, preserving nodata=0 as NaN
        dn_grid, _ = _read_cog_to_grid(
            asset["href"],
            target_grid,
            Resampling.bilinear,
            dst_dtype=np.float32,
            fill_value=np.nan,
        )
        invalid_dn = ~np.isfinite(dn_grid) | (dn_grid <= 0.5)
        refl = dn_grid * scale + offset
        refl = np.clip(refl, 0.0, 1.5).astype(np.float32)
        refl[invalid_dn] = np.nan
        return band_name, refl

    # Early exit if SCL shows zero clear valid data inside AOI (skip downloading 8 spectral bands)
    aoi = target_grid.aoi_mask
    scl_clear_pre = np.isin(scl, S2_CLEAR_SCL_CLASSES) & aoi
    if not np.any(scl_clear_pre) and np.any(aoi):
        for band in bands:
            scaled_bands[band] = np.full(
                (target_grid.height, target_grid.width), np.nan, dtype=np.float32
            )
    else:
        for bname in bands:
            _, arr = _load_one_band(bname)
            scaled_bands[bname] = arr

    # Valid optical clear pixels: clear SCL class AND finite core bands
    clear_scl = np.isin(scl, S2_CLEAR_SCL_CLASSES)
    core_finite = np.ones((target_grid.height, target_grid.width), dtype=bool)
    for b in ("blue", "green", "red", "nir", "swir16"):
        core_finite &= np.isfinite(scaled_bands[b])

    clear_mask = clear_scl & core_finite

    # Quality stats computed strictly inside AOI mask
    aoi = target_grid.aoi_mask
    aoi_total = int(np.sum(aoi))
    if aoi_total > 0:
        aoi_clear = int(np.sum(clear_mask & aoi))
        aoi_valid_data = int(np.sum(core_finite & (scl != 0) & aoi))
        aoi_cloud = int(np.sum(np.isin(scl, (3, 8, 9, 10)) & aoi))
        clear_fraction = aoi_clear / aoi_total
        cloud_shadow_fraction = aoi_cloud / max(1, aoi_valid_data)
        nodata_fraction = 1.0 - (aoi_valid_data / aoi_total)
    else:
        clear_fraction = 0.0
        cloud_shadow_fraction = 1.0
        nodata_fraction = 1.0

    props = item.get("properties", {})
    return {
        "item_id": item.get("id"),
        "datetime": props.get("datetime"),
        "scene_cloud_cover_pct": props.get("eo:cloud_cover"),
        "bands": scaled_bands,
        "scl": scl,
        "clear_mask": clear_mask,
        "quality": {
            "aoi_pixels": aoi_total,
            "aoi_clear_pixels": int(np.sum(clear_mask & aoi)),
            "aoi_clear_fraction": round(float(clear_fraction), 4),
            "aoi_cloud_shadow_fraction": round(float(cloud_shadow_fraction), 4),
            "aoi_nodata_fraction": round(float(nodata_fraction), 4),
        },
    }


def composite_sentinel2_scenes(
    scenes: list[dict[str, Any]],
    target_grid: TargetGrid,
    bands: tuple[str, ...] = S2_BANDS,
) -> dict[str, Any]:
    """Create a cloud-masked median reflectance composite from multiple Sentinel-2 L2A scenes."""
    if not scenes:
        raise ValueError("No Sentinel-2 scenes provided to composite.")

    composited_bands: dict[str, np.ndarray] = {}
    clear_stack = np.stack([s["clear_mask"] for s in scenes], axis=0)
    any_clear = np.any(clear_stack, axis=0)

    for band in bands:
        stack = []
        for s in scenes:
            arr = s["bands"][band].copy()
            arr[~s["clear_mask"]] = np.nan
            stack.append(arr)
        stacked = np.stack(stack, axis=0)
        # Suppress numpy empty-slice warning cleanly with explicit valid mask
        med = np.full((target_grid.height, target_grid.width), np.nan, dtype=np.float32)
        if np.any(any_clear):
            med[any_clear] = np.nanmedian(stacked[:, any_clear], axis=0).astype(np.float32)
        composited_bands[band] = med

    aoi = target_grid.aoi_mask
    aoi_total = max(1, int(np.sum(aoi)))
    aoi_clear = int(np.sum(any_clear & aoi))

    return {
        "scene_ids": [s["item_id"] for s in scenes],
        "acquisition_dates": sorted({str(s["datetime"])[:10] for s in scenes if s.get("datetime")}),
        "bands": composited_bands,
        "clear_mask": any_clear,
        "scene_qualities": [
            {"item_id": s["item_id"], "datetime": s["datetime"], **s["quality"]}
            for s in scenes
        ],
        "quality": {
            "scenes_used": len(scenes),
            "aoi_pixels": int(np.sum(aoi)),
            "aoi_clear_pixels": aoi_clear,
            "aoi_clear_fraction": round(float(aoi_clear / aoi_total), 4),
        },
    }


def load_sentinel1_rtc_scene(
    item: dict[str, Any],
    target_grid: TargetGrid,
) -> dict[str, Any]:
    """Fetch, reproject, and convert Sentinel-1 RTC linear gamma0 VV/VH backscatter to dB."""
    assets = item.get("assets", {})
    sar_db: dict[str, np.ndarray] = {}

    def _load_pol(pol: str) -> tuple[str, np.ndarray]:
        asset = assets.get(pol)
        if not asset or not asset.get("href"):
            return pol, np.full(
                (target_grid.height, target_grid.width), np.nan, dtype=np.float32
            )

        signed_href = sign_pc_href(asset["href"], "sentinel-1-rtc")
        lin_arr, src_nodata = _read_cog_to_grid(
            signed_href,
            target_grid,
            Resampling.bilinear,
            dst_dtype=np.float32,
            fill_value=np.nan,
        )
        valid = np.isfinite(lin_arr) & (lin_arr > 1e-6)
        if src_nodata is not None:
            valid &= lin_arr != src_nodata
        db = np.full_like(lin_arr, np.nan, dtype=np.float32)
        db[valid] = (10.0 * np.log10(lin_arr[valid])).astype(np.float32)
        return pol, np.clip(db, -35.0, 5.0).astype(np.float32)

    for pol in ("vv", "vh"):
        _, arr = _load_pol(pol)
        sar_db[pol] = arr

    valid_sar = np.isfinite(sar_db["vv"]) & np.isfinite(sar_db["vh"])
    ratio_db = np.full((target_grid.height, target_grid.width), np.nan, dtype=np.float32)
    ratio_db[valid_sar] = (sar_db["vh"][valid_sar] - sar_db["vv"][valid_sar]).astype(np.float32)

    aoi = target_grid.aoi_mask
    aoi_total = max(1, int(np.sum(aoi)))
    aoi_valid_sar = int(np.sum(valid_sar & aoi))

    props = item.get("properties", {})
    return {
        "item_id": item.get("id"),
        "datetime": props.get("datetime"),
        "orbit_state": props.get("sat:orbit_state"),
        "vv_db": sar_db["vv"],
        "vh_db": sar_db["vh"],
        "vh_vv_ratio_db": ratio_db,
        "valid_mask": valid_sar,
        "quality": {
            "aoi_valid_sar_pixels": aoi_valid_sar,
            "aoi_valid_sar_fraction": round(float(aoi_valid_sar / aoi_total), 4),
        },
    }


def composite_sentinel1_scenes(
    scenes: list[dict[str, Any]],
    target_grid: TargetGrid,
) -> dict[str, Any]:
    """Average multi-temporal Sentinel-1 RTC dB observations to reduce speckle noise."""
    if not scenes:
        raise ValueError("No Sentinel-1 scenes provided.")

    vv_stack = np.stack([s["vv_db"] for s in scenes], axis=0)
    vh_stack = np.stack([s["vh_db"] for s in scenes], axis=0)
    valid_any = np.any(np.isfinite(vv_stack) & np.isfinite(vh_stack), axis=0)

    vv_mean = np.full((target_grid.height, target_grid.width), np.nan, dtype=np.float32)
    vh_mean = np.full((target_grid.height, target_grid.width), np.nan, dtype=np.float32)
    ratio_mean = np.full((target_grid.height, target_grid.width), np.nan, dtype=np.float32)
    if np.any(valid_any):
        vv_mean[valid_any] = np.nanmean(vv_stack[:, valid_any], axis=0).astype(np.float32)
        vh_mean[valid_any] = np.nanmean(vh_stack[:, valid_any], axis=0).astype(np.float32)
        ratio_mean[valid_any] = (vh_mean[valid_any] - vv_mean[valid_any]).astype(np.float32)

    aoi = target_grid.aoi_mask
    aoi_total = max(1, int(np.sum(aoi)))
    return {
        "scene_ids": [s["item_id"] for s in scenes],
        "acquisition_dates": sorted({str(s["datetime"])[:10] for s in scenes if s.get("datetime")}),
        "vv_db": vv_mean,
        "vh_db": vh_mean,
        "vh_vv_ratio_db": ratio_mean,
        "valid_mask": valid_any,
        "quality": {
            "scenes_used": len(scenes),
            "aoi_valid_sar_fraction": round(float(np.sum(valid_any & aoi) / aoi_total), 4),
        },
    }


def load_esa_worldcover_mask(
    items: list[dict[str, Any]],
    target_grid: TargetGrid,
) -> dict[str, Any]:
    """Load and mosaic ESA WorldCover 10m map tiles onto target_grid and extract Mangrove class 95."""
    classes = np.zeros((target_grid.height, target_grid.width), dtype=np.uint8)
    loaded_ids: list[str] = []

    for item in items:
        map_asset = item.get("assets", {}).get("map")
        if not map_asset or not map_asset.get("href"):
            continue
        signed_href = sign_pc_href(map_asset["href"], "esa-worldcover")
        arr, _ = _read_cog_to_grid(
            signed_href,
            target_grid,
            Resampling.nearest,
            dst_dtype=np.float32,
            fill_value=0.0,
        )
        tile_classes = np.rint(np.nan_to_num(arr, nan=0.0)).astype(np.uint8)
        fill_spots = (classes == 0) & (tile_classes > 0)
        classes[fill_spots] = tile_classes[fill_spots]
        if item.get("id"):
            loaded_ids.append(str(item["id"]))

    mangrove_mask = classes == WORLDCOVER_MANGROVE_CLASS
    aoi = target_grid.aoi_mask
    aoi_total = max(1, int(np.sum(aoi)))
    aoi_mangrove_pixels = int(np.sum(mangrove_mask & aoi))

    return {
        "source_ids": loaded_ids,
        "classes": classes,
        "mangrove_mask": mangrove_mask,
        "aoi_mangrove_pixels": aoi_mangrove_pixels,
        "aoi_mangrove_area_ha": round(float((aoi_mangrove_pixels * target_grid.pixel_area_m2) / 10000.0), 4),
        "aoi_valid_coverage_fraction": round(float(np.sum((classes > 0) & aoi) / aoi_total), 4),
    }
