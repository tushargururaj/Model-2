"""Scientific carbon estimation support module.

Strictly separates:
1. Satellite observations (NDVI, EVI, SAR backscatter — cannot directly measure soil carbon).
2. Model predictions (mapped mangrove extent in hectares & model confidence).
3. Field measurements (optional plot-level AGB, soil organic carbon core data, survival rate, age).
4. Estimated carbon pools and CO2e sequestration with explicit Tier-1/Tier-2 methodology and uncertainty bounds.
"""

from __future__ import annotations

from typing import Any

from tideproof_ai_engine.schemas import FieldCarbonMeasurements


# IPCC 2013 Wetlands Supplement (Chapter 4: Coastal Wetlands) default Tier-1 tropical mangrove benchmarks
# Sources: IPCC (2014) 2013 Supplement to the 2006 IPCC Guidelines: Wetlands; Kauffman et al. (2020)
IPCC_MANGROVE_DEFAULTS = {
    "tropical_estuarine": {
        "mature_agb_mg_ha": 192.0,           # Mg dry biomass / ha (mature tropical riverine/estuarine mangrove)
        "wood_carbon_fraction": 0.451,       # IPCC Table 4.2 tropical mangrove AGB carbon fraction
        "root_to_shoot_ratio": 0.49,         # IPCC Table 4.5 below-ground root : AGB ratio
        "root_carbon_fraction": 0.39,        # IPCC root C fraction
        "tier1_soc_1m_mg_c_ha": 386.0,       # IPCC Table 4.11 global mineral/organic mangrove 1m soil C stock
        "annual_agb_sequestration_mg_c_ha_yr": 4.2,   # Young regenerating stand biomass C uptake rate
        "annual_burial_soc_mg_c_ha_yr": 1.62,         # Mean mangrove sediment organic carbon burial rate
    },
    "tropical_fringe": {
        "mature_agb_mg_ha": 115.0,
        "wood_carbon_fraction": 0.451,
        "root_to_shoot_ratio": 0.49,
        "root_carbon_fraction": 0.39,
        "tier1_soc_1m_mg_c_ha": 280.0,
        "annual_agb_sequestration_mg_c_ha_yr": 2.9,
        "annual_burial_soc_mg_c_ha_yr": 1.15,
    },
    "subtropical_delta": {
        "mature_agb_mg_ha": 85.0,
        "wood_carbon_fraction": 0.451,
        "root_to_shoot_ratio": 0.49,
        "root_carbon_fraction": 0.39,
        "tier1_soc_1m_mg_c_ha": 240.0,
        "annual_agb_sequestration_mg_c_ha_yr": 2.1,
        "annual_burial_soc_mg_c_ha_yr": 0.95,
    },
}

CO2_PER_C_RATIO = 44.0 / 12.0  # Molecular weight ratio CO2 / C = 3.666667


def estimate_mangrove_carbon(
    mangrove_area_ha: float,
    model_confidence: float = 0.75,
    climate_zone: str = "tropical_estuarine",
    mean_ndvi: float | None = None,
    field_measurements: FieldCarbonMeasurements | None = None,
    satellite_summary: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute structured carbon stocks and annual CO2e sequestration without conflating direct obs vs estimates."""
    zone_key = climate_zone if climate_zone in IPCC_MANGROVE_DEFAULTS else "tropical_estuarine"
    defaults = IPCC_MANGROVE_DEFAULTS[zone_key]
    area_ha = max(0.0, float(mangrove_area_ha))

    # Derive simple canopy vigor modifier from optical NDVI strictly as a biomass proxy caveat
    canopy_vigor_factor = 1.0
    if mean_ndvi is not None:
        # Typical closed mangrove NDVI ~0.60-0.80; young/sparse restoration ~0.35-0.55
        canopy_vigor_factor = max(0.35, min(1.15, (float(mean_ndvi) - 0.15) / 0.55))

    has_field_agb = (
        field_measurements is not None
        and field_measurements.measured_above_ground_biomass_mg_ha is not None
    )
    has_field_soc = (
        field_measurements is not None
        and field_measurements.measured_soil_organic_carbon_mg_c_ha is not None
    )
    age_years = field_measurements.plot_age_years if field_measurements is not None else 3.0
    survival_factor = (
        max(0.0, min(1.0, field_measurements.field_survival_pct / 100.0))
        if (field_measurements is not None and field_measurements.field_survival_pct is not None)
        else 1.0
    )

    if has_field_agb:
        agb_mg_ha = float(field_measurements.measured_above_ground_biomass_mg_ha)  # type: ignore[union-attr]
        agb_source = "field_allometry_direct"
    else:
        # Indicative Tier-1 stand scaling with age saturation curve (up to 15 years) and optical vigor proxy
        age_maturity = min(1.0, max(0.15, age_years / 15.0))
        agb_mg_ha = defaults["mature_agb_mg_ha"] * age_maturity * canopy_vigor_factor * survival_factor
        agb_source = "ipcc_tier1_modeled_with_canopy_vigor_proxy"

    agb_c_mg_ha = agb_mg_ha * defaults["wood_carbon_fraction"]
    bgb_mg_ha = agb_mg_ha * defaults["root_to_shoot_ratio"]
    bgb_c_mg_ha = bgb_mg_ha * defaults["root_carbon_fraction"]
    biomass_c_mg_ha = agb_c_mg_ha + bgb_c_mg_ha

    if has_field_soc:
        soc_mg_c_ha = float(field_measurements.measured_soil_organic_carbon_mg_c_ha)  # type: ignore[union-attr]
        soc_source = "field_sediment_core_direct"
    else:
        soc_mg_c_ha = defaults["tier1_soc_1m_mg_c_ha"]
        soc_source = "ipcc_tier1_reference_literature_only_not_satellite_measured"

    total_biomass_c_mg = biomass_c_mg_ha * area_ha
    total_biomass_co2e_t = total_biomass_c_mg * CO2_PER_C_RATIO
    total_soc_c_mg = soc_mg_c_ha * area_ha
    total_soc_co2e_t = total_soc_c_mg * CO2_PER_C_RATIO

    # Annual net CO2e removal (standing incremental biomass growth + soil burial)
    annual_c_rate_mg_ha_yr = (
        defaults["annual_agb_sequestration_mg_c_ha_yr"] * canopy_vigor_factor * survival_factor
        + defaults["annual_burial_soc_mg_c_ha_yr"]
    )
    annual_co2e_t_yr = area_ha * annual_c_rate_mg_ha_yr * CO2_PER_C_RATIO

    # Combine area uncertainty (from AI model confidence) and ecological/allometric uncertainty
    rel_unc_pct = 18.0 if (has_field_agb and has_field_soc) else (32.0 if has_field_agb else 52.0)
    if model_confidence < 0.7:
        rel_unc_pct += round((0.7 - model_confidence) * 40.0, 1)

    estimation_tier = (
        "Tier_3_Field_Calibrated"
        if (has_field_agb and has_field_soc)
        else ("Tier_2_Partial_Field_Biomass" if has_field_agb else "Tier_1_Indicative_No_Field_Sampling")
    )

    return {
        "satellite_observations": satellite_summary or {
            "mean_ndvi": mean_ndvi,
            "soil_carbon_directly_measured": False,
            "note": "Optical/SAR satellites measure canopy reflectance and backscatter structure only; they do not directly sense soil organic carbon.",
        },
        "model_predictions": {
            "predicted_mangrove_area_ha": round(area_ha, 4),
            "model_confidence": round(float(model_confidence), 4),
            "canopy_vigor_index_proxy": round(canopy_vigor_factor, 3),
        },
        "field_measurements": (
            {
                "status": "provided",
                **field_measurements.model_dump(),
            }
            if field_measurements is not None
            else {
                "status": "not_provided",
                "assumed_stand_age_years": age_years,
                "note": "No plot sediment core or DBH allometric field measurements supplied; Tier-1 default assumptions used.",
            }
        ),
        "estimated_carbon": {
            "methodology": "IPCC 2013 Wetlands Supplement (Chapter 4: Coastal Wetlands) + Komiyama/IPCC Root-to-Shoot Allometry",
            "climate_zone": zone_key,
            "estimation_tier": estimation_tier,
            "above_ground_biomass_c_mg_c_ha": round(agb_c_mg_ha, 2),
            "below_ground_root_c_mg_c_ha": round(bgb_c_mg_ha, 2),
            "living_biomass_carbon_stock_mg_c": round(total_biomass_c_mg, 2),
            "living_biomass_co2e_tonnes": round(total_biomass_co2e_t, 2),
            "soil_organic_carbon_1m_mg_c_ha": round(soc_mg_c_ha, 2),
            "soil_organic_carbon_stock_mg_c": round(total_soc_c_mg, 2),
            "soil_organic_carbon_co2e_tonnes": round(total_soc_co2e_t, 2),
            "combined_ecosystem_co2e_tonnes": round(total_biomass_co2e_t + total_soc_co2e_t, 2),
            "estimated_annual_sequestration_co2e_tonnes_yr": round(annual_co2e_t_yr, 2),
            "annual_sequestration_range_co2e_tonnes_yr": [
                round(max(0.0, annual_co2e_t_yr * (1.0 - rel_unc_pct / 100.0)), 2),
                round(annual_co2e_t_yr * (1.0 + rel_unc_pct / 100.0), 2),
            ],
            "combined_uncertainty_pct": round(rel_unc_pct, 1),
            "pool_provenance": {
                "above_ground_biomass": agb_source,
                "soil_organic_carbon": soc_source,
            },
        },
        "scientific_limitations": [
            "Optical (Sentinel-2) and C-band SAR (Sentinel-1) imagery CANNOT directly measure soil organic carbon (SOC) stored in anoxic mangrove sediments.",
            "Soil carbon numbers without field sediment cores represent literature Tier-1 ecosystem reference averages (~386 Mg C/ha) and must NOT be claimed as verified carbon credits.",
            "Young restoration plots (<5 years) accumulate biomass nonlinearly; field DBH/height survival surveys are required for MRV issuance.",
        ],
    }
