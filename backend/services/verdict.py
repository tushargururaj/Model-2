"""Four-verdict decision engine with structured scientific explanations and carbon bounds."""

from __future__ import annotations

from typing import Any

DID_POSITIVE_THRESHOLD = 0.08
Z_SCORE_POSITIVE_THRESHOLD = 1.5


def _compute_indicative_carbon(
    area_ha: float,
    age_months: float,
    verdict: str,
) -> dict[str, Any]:
    """Estimate wide-uncertainty indicative tCO2e range using published mangrove parameters."""
    years = max(1.0, min(age_months / 12.0, 7.0))
    # Published estuarine mangrove above-ground + soil sequestration rates (~18-48 tCO2e/ha/yr)
    low_factor = 18.0 * years
    mid_factor = 31.0 * years
    high_factor = 48.0 * years

    if verdict == "CONSISTENT":
        low = int(round(area_ha * low_factor))
        mid = int(round(area_ha * mid_factor))
        high = int(round(area_ha * high_factor))
        return {
            "status": "indicative",
            "withheld_reason": None,
            "estimate_tco2e_low": low,
            "estimate_tco2e_mid": mid,
            "estimate_tco2e_high": high,
            "unit": "tCO2e",
            "assumptions": [
                f"Uses published tropical estuarine mangrove sequestration range (18–48 tCO2e/ha/yr) over {years:.1f} years.",
                f"Assumes >=70% canopy survival across the {area_ha:.2f} ha claimed polygon.",
            ],
            "uncertainty_note": "Indicative range only; not a substitute for field allometry or sediment carbon cores.",
        }

    if verdict == "DISPUTED":
        reason = "Withheld: overlapping boundary dispute — carbon attribution paused pending adjudication."
    elif verdict == "NOT YET VERIFIABLE":
        reason = "Withheld: insufficient optical evidence (below 55/100 sufficiency gate)."
    else:
        reason = "Withheld: baseline or trajectory contradiction — no verifiable additional sequestration."

    return {
        "status": "withheld",
        "withheld_reason": reason,
        "estimate_tco2e_low": None,
        "estimate_tco2e_mid": None,
        "estimate_tco2e_high": None,
        "unit": "tCO2e",
        "assumptions": [reason],
        "uncertainty_note": "Carbon estimate is withheld until verification criteria and boundary clarity are met.",
    }


def evaluate_verdict(
    claim: dict[str, Any],
    overlap_info: dict[str, Any],
    gmw_eval: dict[str, Any],
    sufficiency: dict[str, Any],
    counterfactual: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate claim strictly in 4-step order: DISPUTED -> NOT YET VERIFIABLE -> CONTRADICTED -> CONSISTENT."""
    overlap_ids = overlap_info["overlap_ids"]
    gmw_pct = gmw_eval["gmw_baseline_overlap_pct"]
    did = counterfactual["did_effect_size"]
    z_score = counterfactual["z_score"]
    p_val = counterfactual["p_value"]
    n_ctrl = counterfactual["matched_control_count"]

    evidence_cannot_establish = [
        "Optical Sentinel-2 indices cannot distinguish assisted manual planting from natural mangrove recruitment.",
        "10m multispectral imagery cannot directly measure below-ground sediment organic carbon stocks.",
        "Species composition and sapling survival density require on-site transect verification.",
    ]

    # 1. Spatial overlap detected -> DISPUTED
    if overlap_ids:
        verdict = "DISPUTED"
        summary = (
            f"Claimed boundary geometrically intersects {len(overlap_ids)} competing claim(s) "
            f"({', '.join(overlap_ids)}) across {overlap_info['total_overlap_ha']:.2f} ha."
        )
        evidence_supports = [
            f"Shapely spatial intersection detected {overlap_info['total_overlap_ha']:.2f} ha of shared area with {', '.join(overlap_ids)}.",
            f"Post-planting DiD NDVI signal is {did:+.2f} relative to {n_ctrl} matched control twins (z = {z_score:.2f}).",
        ]
    # 2. Evidence-sufficiency score below threshold -> NOT YET VERIFIABLE
    elif not sufficiency["is_sufficient"]:
        verdict = "NOT YET VERIFIABLE"
        summary = (
            f"Evidence-sufficiency score ({sufficiency['score_0_100']:.1f}/100) is below the 55.0 "
            f"verification threshold; optical record is currently inconclusive."
        )
        evidence_supports = [
            *sufficiency["explanations"],
        ]
    # 3. High pre-existing GMW baseline OR weak/negative counterfactual divergence -> CONTRADICTED
    elif gmw_eval["has_high_preexisting_cover"] or did < DID_POSITIVE_THRESHOLD or z_score < Z_SCORE_POSITIVE_THRESHOLD:
        verdict = "CONTRADICTED"
        if gmw_eval["has_high_preexisting_cover"]:
            summary = (
                f"Claim is contradicted by {gmw_pct:.1f}% pre-existing Global Mangrove Watch canopy "
                f"prior to the claimed {claim['claimed_planting_date']} planting date."
            )
            evidence_supports = [
                gmw_eval["assessment"],
                f"Counterfactual DiD NDVI shift ({did:+.2f}, z = {z_score:.2f}) shows no additionality over intact baseline.",
            ]
        else:
            summary = (
                f"Observed spectral trajectory (DiD = {did:+.2f}, z = {z_score:.2f}) does not "
                f"significantly exceed {n_ctrl} unplanted tidal control twins."
            )
            evidence_supports = [
                gmw_eval["assessment"],
                f"Claim NDVI change ({counterfactual['delta_claim']:+.2f}) closely tracks matched mudflat controls ({counterfactual['delta_controls_mean']:+.2f}).",
            ]
    # 4. Low baseline + statistically strong positive gain over matched control twins -> CONSISTENT
    else:
        verdict = "CONSISTENT"
        summary = (
            f"Observed trajectory is consistent with restoration: +{did:.2f} DiD NDVI gain over "
            f"{n_ctrl} matched control twins (z = {z_score:.2f}, p = {p_val:.4f}) on a low-cover ({gmw_pct:.1f}%) baseline."
        )
        evidence_supports = [
            gmw_eval["assessment"],
            f"Pre-planting NDVI matches control twins (Δ = {counterfactual['pre_planting_ndvi_delta']:+.2f}), supporting baseline comparability.",
            f"Post-planting NDVI gained {counterfactual['delta_claim']:+.2f} vs. {counterfactual['delta_controls_mean']:+.2f} in controls (percentile rank {counterfactual['percentile_rank']:.0f}%).",
        ]

    carbon = _compute_indicative_carbon(
        area_ha=float(claim["area_hectares"]),
        age_months=float(sufficiency["age_months"]),
        verdict=verdict,
    )

    return {
        "verdict": verdict,
        "verdict_explanation": {
            "summary": summary,
            "key_signals": evidence_supports,
            "caveats": evidence_cannot_establish,
            "evidence_supports": evidence_supports,
            "evidence_cannot_establish": evidence_cannot_establish,
        },
        "indicative_carbon": carbon,
    }
