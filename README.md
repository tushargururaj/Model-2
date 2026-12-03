# TideProof

**Evidence-driven mangrove restoration verification and audit intelligence platform** by **Team EcoVoxels**.

---

## One-Command Offline Startup

Run both the FastAPI backend and Vite frontend together (100% offline using the bundled SQLite database):

**Windows:**
```powershell
.\start_tideproof.bat
```

**Cross-platform Python:**
```powershell
.\.venv\Scripts\python.exe start_tideproof.py
```

---

## Architecture Overview

```text
data_pipeline/ (GeoPandas, Shapely, Rasterio, NumPy)
   └─▶ backend/tideproof.db (SQLite: claims, time_series, gmw_baseline, source_records, audit_ledger)
         └─▶ backend/ (FastAPI, startup in-memory cache, Shapely overlaps, Scikit-learn NearestNeighbors DiD, SHA-256 ledger, 160-case validation)
               └─▶ frontend/ (React, TypeScript, Tailwind CSS, MapLibre GL JS + offline coastal GeoJSON fallback, Recharts, jsPDF)
```

- `backend/` — FastAPI API, spatial overlap & GMW baseline engine, 0–100 evidence-sufficiency gate, counterfactual DiD engine, 4-verdict decision tree, tamper-evident SHA-256 audit ledger, and 160-case adversarial validation suite.
- `data_pipeline/` — Offline preprocessing & caching scripts (`GeoPandas`, `Shapely`, `Rasterio`, `NumPy`, `Pandas`) that populate SQLite.
- `frontend/` — 5-tab Urban Air–inspired interface (`Intelligence Map`, `Claim Verification`, `Audit Trail`, `Validation`, `Inspection Planner`) with client-side PDF dossier export.
- `docs/` — [`API_CONTRACT.md`](docs/API_CONTRACT.md), [`DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md), [`GIT_WORKFLOW.md`](docs/GIT_WORKFLOW.md).

---

## Key Scientific Assumptions

- **Counterfactual Matching:** Plots are matched via standardized `NearestNeighbors` (`k=5`) on pre-restoration NDVI, MNDWI, and pre-planting trend against unplanted coastal control patches.
- **Indicative Carbon Bounds:** Displayed only for `CONSISTENT` claims using published tropical estuarine mangrove sequestration ranges (`18–48 tCO2e/ha/yr`, wide uncertainty interval); withheld for `CONTRADICTED`, `NOT YET VERIFIABLE`, and `DISPUTED` claims.
- **Data Provenance:** `CLM-2024-001` and `CLM-2024-002` carry verified Element84 EarthSearch Sentinel-2 L2A STAC scene metadata paired with synthetic/demo quarterly time series; all other plots are clearly labeled `Synthetic / Demo`.

---

## Explicit Limitations

- **Optical Resolution & Clouds:** Tropical monsoon cloud cover (>55%) and sub-pixel plot sizes (<0.4 ha at 10m Sentinel-2 resolution) limit observability of young saplings (<14 months).
- **Attribution Scope:** Optical indices cannot distinguish assisted planting from natural recruitment or directly measure below-ground sediment organic carbon. TideProof is an audit-intelligence tool, not a legal carbon certification.
- **Ledger Anchoring:** The local SQLite SHA-256 hash chain is **tamper-evident** (not tamper-proof); a full database rebuild by a privileged attacker is only detectable if the head hash was previously published or anchored externally.

---

## Production & Public Deployment

1. Configure environment variables using [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example):
   - Set `TIDEPROOF_ENV=production`
   - Set `TIDEPROOF_JWT_SECRET` to a random secret (`>= 32` characters)
   - Set `TIDEPROOF_CORS_ORIGINS` to your deployed frontend origin(s)
   - Point `TIDEPROOF_DB_PATH` and `TIDEPROOF_UPLOAD_DIR` to persistent storage (never reset or overwrite an existing database)
2. Build the frontend:
   ```powershell
   cd frontend
   npm ci
   npm run build
   ```
3. Run the FastAPI backend:
   ```powershell
   uvicorn backend.main:app --host 0.0.0.0 --port 8000
   ```
   Or deploy using the included `Dockerfile` / `render.yaml` / `Procfile` with persistent disk mounted at `/data`.
