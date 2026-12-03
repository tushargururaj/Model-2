"""Configuration constants for the independent TideProof AI/ML engine."""

from __future__ import annotations

import os
from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("TIDEPROOF_AI_DATA_DIR", ENGINE_ROOT / "data"))
ARTIFACTS_DIR = Path(os.getenv("TIDEPROOF_AI_ARTIFACTS_DIR", ENGINE_ROOT / "artifacts"))
DOCS_DIR = ENGINE_ROOT / "docs"

# Public keyless STAC APIs
EARTHSEARCH_STAC_URL = os.getenv(
    "TIDEPROOF_AI_EARTHSEARCH_URL",
    "https://earth-search.aws.element84.com/v1",
)
PLANETARY_COMPUTER_STAC_URL = os.getenv(
    "TIDEPROOF_AI_PC_URL",
    "https://planetarycomputer.microsoft.com/api/stac/v1",
)
PLANETARY_COMPUTER_SAS_URL = os.getenv(
    "TIDEPROOF_AI_PC_SAS_URL",
    "https://planetarycomputer.microsoft.com/api/sas/v1/token",
)

# Sentinel-2 Level-2A bands used by the AI engine (aligned to 10m UTM grid)
S2_BANDS: tuple[str, ...] = (
    "blue",       # B02 (10m)
    "green",      # B03 (10m)
    "red",        # B04 (10m)
    "rededge1",   # B05 (20m -> resampled 10m)
    "rededge2",   # B06 (20m -> resampled 10m)
    "nir",        # B08 (10m)
    "swir16",     # B11 (20m -> resampled 10m)
    "swir22",     # B12 (20m -> resampled 10m)
)

# Sentinel-2 SCL classes considered valid clear observations:
# 2: Dark features, 4: Vegetation, 5: Bare soils/non-vegetated, 6: Water, 7: Unclassified
S2_CLEAR_SCL_CLASSES: tuple[int, ...] = (2, 4, 5, 6, 7)
# Cloud/shadow/defective classes masked out: 0 (No Data), 1 (Saturated/Defective),
# 3 (Cloud Shadows), 8 (Cloud Med), 9 (Cloud High), 10 (Thin Cirrus), 11 (Snow/Ice)
S2_CLOUD_MASK_CLASSES: tuple[int, ...] = (0, 1, 3, 8, 9, 10, 11)

# ESA WorldCover 10m class code for Mangroves
WORLDCOVER_MANGROVE_CLASS = 95

# Feature channel ordering fed to U-Net and tabular classifiers
FEATURE_NAMES: tuple[str, ...] = (
    "blue",
    "green",
    "red",
    "rededge1",
    "rededge2",
    "nir",
    "swir16",
    "swir22",
    "ndvi",
    "mndwi",
    "ndwi",
    "evi",
    "s1_vv_db",
    "s1_vh_db",
    "s1_vh_vv_ratio",
)

TARGET_RESOLUTION_M = 10.0
DEFAULT_CLOUD_COVER_MAX = 35.0
DEFAULT_API_TIMEOUT_SEC = 25.0
