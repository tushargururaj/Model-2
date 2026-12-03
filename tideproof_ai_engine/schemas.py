"""Pydantic schemas for the independent TideProof AI/ML engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DateWindow(BaseModel):
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD")


class PlotEvaluationRequest(BaseModel):
    geometry: dict[str, Any] = Field(..., description="GeoJSON Polygon or Feature in EPSG:4326")
    baseline_window: DateWindow | None = Field(default=None, description="Optional earlier monitoring window (YYYY-MM-DD)")
    monitoring_window: DateWindow = Field(..., description="Later/current monitoring window (YYYY-MM-DD)")
    max_cloud_cover_pct: float = Field(default=35.0, ge=0.0, le=100.0)
    include_sar: bool = Field(default=True, description="Include Sentinel-1 RTC backscatter if available")
    include_reference_layer: bool = Field(default=True, description="Include ESA WorldCover 2021 mangrove overlap")
    model_name: Literal["auto", "unet", "random_forest", "hist_gbdt", "ensemble"] = "auto"


class FieldCarbonMeasurements(BaseModel):
    measured_above_ground_biomass_mg_ha: float | None = Field(default=None, ge=0.0)
    measured_soil_organic_carbon_mg_c_ha: float | None = Field(default=None, ge=0.0)
    field_survival_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    plot_age_years: float = Field(default=3.0, gt=0.0, le=100.0)
    measurement_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: str | None = None


class CarbonEstimateRequest(BaseModel):
    mangrove_area_ha: float = Field(..., ge=0.0, le=500_000.0)
    model_confidence: float = Field(default=0.75, ge=0.0, le=1.0)
    climate_zone: Literal["tropical_estuarine", "tropical_fringe", "subtropical_delta"] = "tropical_estuarine"
    field_measurements: FieldCarbonMeasurements | None = None


class EpochObservationSummary(BaseModel):
    window_label: str
    status: Literal["ok", "no_imagery", "cloud_obscured"]
    scene_id: str | None = None
    acquisition_date: str | None = None
    collection: str | None = None
    scene_cloud_cover_pct: float | None = None
    polygon_valid_pixel_ratio: float = 0.0
    polygon_cloud_masked_ratio: float = 0.0
    mean_ndvi: float | None = None
    mean_mndwi: float | None = None
    mean_ndwi: float | None = None
    mean_evi: float | None = None
    sar_scene_id: str | None = None
    sar_acquisition_date: str | None = None
    mean_vv_db: float | None = None
    mean_vh_db: float | None = None
    mangrove_fraction: float | None = None
    estimated_mangrove_area_ha: float | None = None
    mean_model_probability: float | None = None
    source_metadata: dict[str, Any] = Field(default_factory=dict)
