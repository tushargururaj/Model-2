"""Geospatial raster and vector utilities for Sentinel-2 NDVI/MNDWI processing."""

from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry


def compute_ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    """Compute Normalized Difference Vegetation Index: (NIR - Red) / (NIR + Red).

    Zero-sum denominators and invalid pixels evaluate to NaN; valid values are clipped to [-1, 1].
    """
    nir_f = nir.astype(np.float32, copy=False)
    red_f = red.astype(np.float32, copy=False)
    denom = nir_f + red_f
    with np.errstate(divide="ignore", invalid="ignore"):
        ndvi = np.where(denom == 0.0, np.nan, (nir_f - red_f) / denom)
    return np.clip(ndvi, -1.0, 1.0)


def compute_mndwi(green: np.ndarray, swir: np.ndarray) -> np.ndarray:
    """Compute Modified Normalized Difference Water Index: (Green - SWIR) / (Green + SWIR).

    Zero-sum denominators and invalid pixels evaluate to NaN; valid values are clipped to [-1, 1].
    """
    green_f = green.astype(np.float32, copy=False)
    swir_f = swir.astype(np.float32, copy=False)
    denom = green_f + swir_f
    with np.errstate(divide="ignore", invalid="ignore"):
        mndwi = np.where(denom == 0.0, np.nan, (green_f - swir_f) / denom)
    return np.clip(mndwi, -1.0, 1.0)


def _to_geometry(polygon: BaseGeometry | dict[str, Any]) -> BaseGeometry:
    """Convert a GeoJSON-like dict or Shapely geometry into a Shapely BaseGeometry."""
    return shape(polygon) if isinstance(polygon, dict) else polygon


def clip_raster_to_polygon(
    raster_path: str | Path,
    polygon: BaseGeometry | dict[str, Any],
    polygon_crs: str = "EPSG:4326",
) -> tuple[np.ndarray, dict[str, Any]]:
    """Clip a single-band GeoTIFF raster to a claim polygon.

    Reprojects the polygon from `polygon_crs` to the raster's native CRS before masking.

    Returns:
        Tuple of (clipped 2D float32 array with NaN outside polygon, updated raster profile).
    """
    geom = _to_geometry(polygon)
    with rasterio.open(raster_path) as src:
        reprojected = gpd.GeoSeries([geom], crs=polygon_crs).to_crs(src.crs).iloc[0]
        clipped, out_transform = mask(
            src,
            [reprojected],
            crop=True,
            filled=True,
            nodata=np.nan,
        )
        band = clipped[0].astype(np.float32, copy=False)
        if src.nodata is not None and not np.isnan(src.nodata):
            band = np.where(band == src.nodata, np.nan, band)

        profile = src.profile.copy()
        profile.update(
            height=band.shape[0],
            width=band.shape[1],
            transform=out_transform,
            dtype="float32",
            nodata=np.nan,
        )
        return band, profile


def extract_spectral_indices_for_claims(
    claims_gdf: gpd.GeoDataFrame,
    band_paths: dict[str, str | Path],
    observation_date: str,
    claim_id_col: str = "claim_code",
) -> pd.DataFrame:
    """Compute mean NDVI, mean MNDWI, and valid pixel ratio for each claim polygon.

    Args:
        claims_gdf: GeoDataFrame containing claim geometries (with CRS set).
        band_paths: Mapping with keys `'red'`, `'green'`, `'nir'`, `'swir'` pointing to GeoTIFFs.
        observation_date: Observation timestamp string (e.g. `'2024-01'`).
        claim_id_col: Column in `claims_gdf` identifying each claim.

    Returns:
        DataFrame with columns `['claim_code', 'date', 'ndvi', 'mndwi', 'valid_pixel_ratio']`.
    """
    required_bands = ("red", "green", "nir", "swir")
    missing = [b for b in required_bands if b not in band_paths]
    if missing:
        raise ValueError(f"Missing required Sentinel-2 band paths: {missing}")

    src_crs = str(claims_gdf.crs or "EPSG:4326")
    records: list[dict[str, Any]] = []

    for _, row in claims_gdf.iterrows():
        geom = row.geometry
        red, _ = clip_raster_to_polygon(band_paths["red"], geom, polygon_crs=src_crs)
        green, _ = clip_raster_to_polygon(band_paths["green"], geom, polygon_crs=src_crs)
        nir, _ = clip_raster_to_polygon(band_paths["nir"], geom, polygon_crs=src_crs)
        swir, _ = clip_raster_to_polygon(band_paths["swir"], geom, polygon_crs=src_crs)

        ndvi = compute_ndvi(nir, red)
        mndwi = compute_mndwi(green, swir)

        valid_mask = ~np.isnan(ndvi) & ~np.isnan(mndwi)
        total_pixels = int(valid_mask.size)
        valid_pixels = int(np.count_nonzero(valid_mask))
        valid_ratio = round(valid_pixels / total_pixels, 4) if total_pixels > 0 else 0.0

        records.append(
            {
                "claim_code": row[claim_id_col],
                "date": observation_date,
                "ndvi": round(float(np.nanmean(ndvi)), 4) if valid_pixels > 0 else np.nan,
                "mndwi": round(float(np.nanmean(mndwi)), 4) if valid_pixels > 0 else np.nan,
                "valid_pixel_ratio": valid_ratio,
            }
        )

    return pd.DataFrame.from_records(records)


def compute_gmw_overlap_pct(
    claim_geom: BaseGeometry | dict[str, Any],
    gmw_gdf: gpd.GeoDataFrame,
    metric_crs: str = "EPSG:32644",
) -> float:
    """Calculate percentage of a claim polygon already covered by GMW baseline polygons."""
    geom = _to_geometry(claim_geom)
    claim_metric = gpd.GeoSeries([geom], crs="EPSG:4326").to_crs(metric_crs).iloc[0]
    if claim_metric.area <= 0 or gmw_gdf.empty:
        return 0.0

    gmw_metric = gmw_gdf.to_crs(metric_crs)
    intersections = gmw_metric.geometry.intersection(claim_metric)
    overlap_area = float(intersections.area.sum())
    pct = (overlap_area / float(claim_metric.area)) * 100.0
    return round(min(max(pct, 0.0), 100.0), 2)
