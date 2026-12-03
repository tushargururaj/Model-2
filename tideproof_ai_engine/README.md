# TideProof Independent AI/ML Engine (`tideproof_ai_engine`)

An isolated, scientifically traceable AI/ML mangrove monitoring and carbon-estimation module built alongside TideProof with **zero modifications** to the existing platform.

## Capabilities
- **Real Satellite Retrieval (`satellite/`):** Queries Element84 EarthSearch (`sentinel-2-l2a`) and Microsoft Planetary Computer (`sentinel-1-rtc`, `esa-worldcover` v200) COGs, applies STAC scaling/offsets, SCL cloud/shadow masking, local UTM grid alignment (`10m`), exact GeoJSON polygon clipping, and spectral/SAR feature extraction (`NDVI`, `MNDWI`, `NDWI`, `EVI`, `S1 VV/VH dB`).
- **Dataset Preparation (`dataset/`):** Builds geographically disjoint 128×128 multi-sensor training/validation/test tiles across Indian & Southeast Asian mangrove deltas (`Sundarbans`, `Bhitarkanika`, `Godavari-Coringa`, `Matang`, `Krabi`, `Pichavaram`, `Muthupet`).
- **Multi-Architecture Model Benchmark (`models/`):** Trains and evaluates PyTorch 2D `MangroveUNet`, `RandomForestClassifier`, `HistGradientBoostingClassifier`, and a probability `Ensemble`, scoring Precision, Recall, F1, and IoU on a geographically independent Tamil Nadu test set.
- **Plot Evaluation (`evaluation/`):** Evaluates any valid WGS84 GeoJSON Polygon over baseline & monitoring date ranges, computing mangrove area (`ha`, `m²`), multi-date vegetation gain/loss, cloud/no-imagery quality status, confidence, and limitations.
- **Scientific Carbon Support (`carbon/`):** Strictly separates direct satellite indices, AI area predictions, optional plot field core/DBH measurements, and IPCC 2013 Wetlands Supplement Tier-1/2/3 estimates.
- **Independent FastAPI Service (`api/`):** Exposes `/health`, `/api/v1/model-info`, `/api/v1/evaluate-plot`, and `/api/v1/carbon-estimate`.

## Setup

Using the verified Python 3.12 environment (`tideproof_ai_engine/requirements.txt`):

```powershell
# All runtime dependencies are standard scientific Python + PyTorch + Rasterio + FastAPI
pip install -r tideproof_ai_engine/requirements.txt
```

## Execution Guide (from `tideproof-main` root)

### 1. Prepare Real Labelled Satellite Dataset
```powershell
python -m tideproof_ai_engine.dataset.prepare_dataset
```

### 2. Train Models & Generate Evaluation Report
```powershell
python -m tideproof_ai_engine.models.train
```
Outputs weights (`mangrove_unet.pt`, `mangrove_rf.joblib`, `mangrove_hgbdt.joblib`), `normalization_stats.json`, `metrics.json`, and `docs/MODEL_EVALUATION_REPORT.md`.

### 3. Run Independent API Service
```powershell
uvicorn tideproof_ai_engine.api.app:app --host 127.0.0.1 --port 8021
```

### 4. Run Independent Test Suite
```powershell
pytest tideproof_ai_engine/tests -v
```
See [docs/INTEGRATION_INTERFACE.md](./docs/INTEGRATION_INTERFACE.md) and [docs/MODEL_EVALUATION_REPORT.md](./docs/MODEL_EVALUATION_REPORT.md) for API contracts and benchmark results.
