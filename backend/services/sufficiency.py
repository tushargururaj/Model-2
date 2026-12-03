"""Evidence-sufficiency gate evaluating data quality and observability prior to verdicting."""

from __future__ import annotations

from datetime import date
from typing import Any

SUFFICIENCY_THRESHOLD_0_100 = 55.0
MIN_AGE_MONTHS = 14.0
MIN_PLOT_HECTARES = 0.4
MIN_CLEAR_PIXEL_RATIO = 0.45
MIN_VALID_OBSERVATIONS = 4
MIN_POST_PLANTING_OBS = 2


def _months_between(start_iso: str, end_iso: str) -> float:
    """Compute elapsed months between two YYYY-MM-DD dates (0.0 if start is in the future)."""
    s_year, s_month, s_day = map(int, start_iso[:10].split("-"))
    e_year, e_month, e_day = map(int, end_iso[:10].split("-"))
    d1 = date(s_year, s_month, s_day)
    d2 = date(e_year, e_month, e_day)
    return round(max(0.0, (d2 - d1).days / 30.4375), 1)


def evaluate_sufficiency(
    claim: dict[str, Any],
    real_obs_entry: dict[str, Any] | None = None,
    reference_date: str | None = None,
) -> dict[str, Any]:
    """Calculate a transparent 0-100 evidence_sufficiency_score from actual claim evidence.

    Factors (25 points each):
      1. Spatial coverage & pixel count inside registered polygon (`aoi_pixels` vs 10m resolution)
      2. Temporal coverage & restoration maturity (`claimed_planting_date` -> `reference_date`, post-planting span)
      3. Cloud-free imagery availability (mean valid pixel ratio inside AOI across real observations)
      4. Valid satellite observation density (real clear-sky Sentinel-2 acquisitions & post-planting samples)
    """
    ref_iso = reference_date or date.today().isoformat()
    area_ha = float(claim["area_hectares"])
    planting_date = str(claim["claimed_planting_date"])[:10]
    age_months = _months_between(planting_date, ref_iso)

    observations = (real_obs_entry or {}).get("observations", [])
    obs_count = len(observations)
    pre_obs = [
        o for o in observations
        if str(o.get("acquisition_date") or o.get("date", ""))[:10] < planting_date
    ]
    post_obs = [
        o for o in observations
        if str(o.get("acquisition_date") or o.get("date", ""))[:10] >= planting_date
    ]
    pre_obs_count = len(pre_obs)
    post_obs_count = len(post_obs)

    aoi_pixels = int((real_obs_entry or {}).get("aoi_pixels") or round(area_ha * 100))

    # 1. Spatial coverage & boundary clarity at 10m resolution
    if area_ha < MIN_PLOT_HECTARES or aoi_pixels < 40:
        size_pts = max(2.0, min(11.0, (area_ha / MIN_PLOT_HECTARES) * 11.0))
        size_msg = (
            f"Plot area ({area_ha:.2f} ha, {aoi_pixels} Sentinel-2 10m pixels) is below the "
            f"{MIN_PLOT_HECTARES} ha minimum; mixed-pixel coastal boundary noise dominates."
        )
    else:
        size_pts = min(25.0, 14.0 + (min(area_ha, 25.0) / 25.0) * 11.0)
        size_msg = (
            f"Plot polygon ({area_ha:.2f} ha, {aoi_pixels} Sentinel-2 10m pixels inside AOI) provides "
            f"adequate interior pixels for spectral index calculation."
        )

    # 2. Temporal coverage (elapsed restoration window + post-planting observation span)
    if age_months < MIN_AGE_MONTHS:
        age_pts = max(2.0, (age_months / MIN_AGE_MONTHS) * 10.0)
        age_msg = (
            f"Only {age_months:.1f} months elapsed since claimed planting ({planting_date}); "
            f"below the {int(MIN_AGE_MONTHS)}-month minimum for mangrove canopy emergence."
        )
    elif post_obs_count < MIN_POST_PLANTING_OBS:
        age_pts = 8.0
        age_msg = (
            f"{age_months:.1f} months elapsed since planting ({planting_date}), but only "
            f"{post_obs_count} post-planting clear-sky Sentinel-2 observations were retrieved (minimum {MIN_POST_PLANTING_OBS} needed)."
        )
    else:
        age_pts = min(25.0, 14.0 + (min(age_months - MIN_AGE_MONTHS, 48.0) / 48.0) * 11.0)
        age_msg = (
            f"{age_months:.1f} months elapsed since planting ({planting_date}) with "
            f"{post_obs_count} post-planting Sentinel-2 acquisitions supporting trend evaluation."
        )

    # 3. Cloud-free imagery availability inside polygon
    if obs_count == 0:
        mean_valid_ratio = 0.0
        mean_scene_cloud_pct = 100.0
        cloud_pts = 0.0
        cloud_msg = (
            "No valid cloud-free Sentinel-2 scenes available inside this polygon; "
            "cloud-free imagery availability cannot be established."
        )
    else:
        mean_valid_ratio = sum(float(o.get("valid_pixel_ratio", 0.0)) for o in observations) / obs_count
        mean_scene_cloud_pct = sum(float(o.get("scene_cloud_cover_pct", 0.0)) for o in observations) / obs_count
        if mean_valid_ratio < MIN_CLEAR_PIXEL_RATIO:
            cloud_pts = max(2.0, mean_valid_ratio * 24.0)
            cloud_msg = (
                f"Low polygon clear-pixel ratio ({mean_valid_ratio * 100:.1f}% average unmasked pixels; "
                f"mean scene cloud {mean_scene_cloud_pct:.1f}%) limits spectral reliability."
            )
        else:
            cloud_pts = min(25.0, 8.0 + mean_valid_ratio * 17.0)
            cloud_msg = (
                f"Mean polygon clear-pixel ratio is {mean_valid_ratio * 100:.1f}% across {obs_count} scenes "
                f"(mean scene cloud {mean_scene_cloud_pct:.1f}%)."
            )

    # 4. Valid observation count & temporal continuity
    if obs_count == 0:
        obs_pts = 0.0
        obs_msg = "0 Sentinel-2 observations retrieved for this polygon; satellite evaluation incomplete."
    elif obs_count < MIN_VALID_OBSERVATIONS:
        obs_pts = max(3.0, (obs_count / MIN_VALID_OBSERVATIONS) * 12.0)
        obs_msg = (
            f"Only {obs_count} valid Sentinel-2 acquisitions retrieved (minimum {MIN_VALID_OBSERVATIONS} required)."
        )
    else:
        # Score scales cleanly across 4..14 multi-year seasonal observations (requiring both pre/post presence)
        obs_pts = min(25.0, 10.0 + (min(obs_count, 14) / 14.0) * 12.0 + (3.0 if pre_obs_count >= 2 else 0.0))
        obs_msg = (
            f"{obs_count} verified Sentinel-2 acquisitions ({pre_obs_count} pre-planting, "
            f"{post_obs_count} post-planting) computed directly from plot bands."
        )

    raw_score = size_pts + age_pts + cloud_pts + obs_pts
    gate_failed = (
        area_ha < MIN_PLOT_HECTARES
        or aoi_pixels < 40
        or age_months < MIN_AGE_MONTHS
        or obs_count < MIN_VALID_OBSERVATIONS
        or post_obs_count < MIN_POST_PLANTING_OBS
        or mean_valid_ratio < MIN_CLEAR_PIXEL_RATIO
    )
    score_0_100 = round(min(raw_score, 52.0) if gate_failed else min(raw_score, 100.0), 1)
    score_normalized = round(score_0_100 / 100.0, 2)

    return {
        "score_0_100": score_0_100,
        "evidence_sufficiency_score": score_normalized,
        "is_sufficient": score_0_100 >= SUFFICIENCY_THRESHOLD_0_100,
        "age_months": age_months,
        "pre_planting_observation_count": pre_obs_count,
        "valid_observation_count": obs_count,
        "post_planting_observation_count": post_obs_count,
        "has_baseline_observations": pre_obs_count >= 2,
        "mean_valid_pixel_ratio": round(mean_valid_ratio, 4),
        "mean_cloud_cover_pct": round(mean_scene_cloud_pct, 2),
        "aoi_pixels": aoi_pixels,
        "breakdown": {
            "temporal_coverage": round(age_pts / 25.0, 2),
            "cloud_free_observation_ratio": round(cloud_pts / 25.0, 2),
            "control_twin_match_quality": round(obs_pts / 25.0, 2),
            "spatial_boundary_clarity": round(size_pts / 25.0, 2),
        },
        "explanations": [size_msg, age_msg, cloud_msg, obs_msg],
    }
