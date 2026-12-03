# TideProof Independent AI/ML Engine — Model Evaluation Report

- **Generated (UTC):** `2026-12-03T16:24:34.748803+00:00`
- **Label Reference:** `ESA WorldCover 2021 v200 (class 95 = Mangroves)`
- **Optical Input:** `Sentinel-2 L2A (8 bands + NDVI, MNDWI, NDWI, EVI) via Element84 EarthSearch COGs`
- **Radar Input:** `Sentinel-1 RTC (VV dB, VH dB, VH-VV ratio + availability flag) via Microsoft Planetary Computer`
- **Selected Primary Model:** `unet` (selected strictly by Validation IoU)

## 1. Geographically Disjoint Dataset Splits

| Split | Regions | Patches | Valid Clear Pixels | Mangrove Pixels | Non-Mangrove Pixels |
|---|---|---:|---:|---:|---:|
| train | Bhitarkanika, Godavari-Coringa, Sundarbans, Sundarbans-Agri | 8 | 111,938 | 66,995 | 44,943 |
| val | Krabi-Thailand, Matang-Malaysia | 3 | 33,360 | 14,797 | 18,563 |
| test | Muthupet-TN, Pichavaram-Agri, Pichavaram-TN | 4 | 49,297 | 7,809 | 41,488 |

## 2. Model Comparison on Geographically Independent Test Set (Pichavaram & Muthupet, Tamil Nadu)

| Model | Val Threshold | Precision | Recall | F1-Score | IoU | Accuracy | Balanced Acc |
|---|---:|---:|---:|---:|---:|---:|---:|
| **unet** | 0.550 | 0.8617 | 0.6750 | 0.7570 | 0.6090 | 0.9314 | 0.8273 |
| **random_forest** | 0.300 | 0.7455 | 0.9146 | 0.8214 | 0.6970 | 0.9370 | 0.9279 |
| **hist_gbdt** | 0.250 | 0.7612 | 0.9041 | 0.8265 | 0.7043 | 0.9399 | 0.9253 |
| **ensemble** | 0.425 | 0.7910 | 0.9047 | 0.8440 | 0.7302 | 0.9470 | 0.9299 |

## 3. Validation vs Test Breakdown

| Model | Val F1 | Val IoU | Test F1 | Test IoU |
|---|---:|---:|---:|---:|
| unet | 0.8486 | 0.7370 | 0.7570 | 0.6090 |
| random_forest | 0.7612 | 0.6145 | 0.8214 | 0.6970 |
| hist_gbdt | 0.7795 | 0.6386 | 0.8265 | 0.7043 |
| ensemble | 0.8222 | 0.6981 | 0.8440 | 0.7302 |

## 4. Per-Patch Geographically Independent Test Breakdown (`unet`)

| Patch ID | Region | Precision | Recall | F1-Score | IoU | Mangrove Pixels |
|---|---|---:|---:|---:|---:|---:|
| `pichavaram_01` | Pichavaram-TN | 0.9473 | 0.8971 | 0.9216 | 0.8545 | 4,793 |
| `pichavaram_02_inland` | Pichavaram-Agri | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0 |
| `muthupet_01` | Muthupet-TN | 0.7150 | 0.3219 | 0.4440 | 0.2853 | 3,016 |
| `muthupet_02_fringe` | Muthupet-TN | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0 |

## 5. Training Configuration & Compute

- **Compute Device:** `cuda`
- **U-Net Best Epoch:** `12 / 80` (pos_weight=0.671)
- **Random Forest:** `200 trees, max_depth=18, balanced_subsample, 100k stratified/sampled train pixels`
- **HistGradientBoosting:** `250 iterations, max_depth=8, lr=0.06, balanced class weight`

## 6. Known Limitations & Scientific Uncertainty

1. **Weak Label Reference Limitations:** ESA WorldCover 2021 (10m) has documented omission errors on narrow riverine fringes and young (<3 yr) sparse mangrove saplings whose canopy looks optically similar to mudflats or saltmarsh.
2. **Geographic Domain Shift:** Training deltas (Sundarbans, Bhitarkanika, Godavari) differ in tidal turbidity, salinity, and surrounding aquaculture/agriculture from Tamil Nadu (Pichavaram, Muthupet) and Southeast Asia (Matang, Krabi).
3. **Spectral Ambiguity:** Terrestrial coastal casuarina/prosopis plantations and flooded paddy fields can exhibit high NDVI+water adjacency; Sentinel-1 VH/VV cross-polarization helps separate woody canopy structure from smooth floodwater.
4. **Cloud Obstruction:** Dense monsoon cloud cover leaves gaps even in multi-scene Sentinel-2 composites; predictions drop confidence proportionally to missing clear optical fraction.
5. **Soil Carbon Non-Observability:** Neither Sentinel-2 nor Sentinel-1 directly measures sediment organic carbon; carbon calculations require explicit Tier-1 uncertainty bounds or plot sediment cores.
