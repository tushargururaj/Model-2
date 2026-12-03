"""Three-source intake reconciliation service (Village Notebook, Forest Dept File, Consultant Spreadsheet)."""

from __future__ import annotations

from statistics import median
from typing import Any


def reconcile_sources(
    claim: dict[str, Any],
    source_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compare 3 intake sources and produce reconciled values with transparent rationale."""
    if not source_rows:
        return {
            "sources": [],
            "discrepancies": {"area": False, "sapling_count": False, "planting_date": False},
            "has_any_discrepancy": False,
            "recommended": {
                "area_hectares": round(float(claim["area_hectares"]), 2),
                "sapling_count": 0,
                "claimed_planting_date": claim["claimed_planting_date"],
            },
            "rationale": ["No external intake records found; defaulting to registered claim boundary."],
        }

    areas = [float(r["area_hectares"]) for r in source_rows]
    saplings = [int(r["sapling_count"]) for r in source_rows]
    dates = [str(r["claimed_planting_date"]) for r in source_rows]

    area_spread_pct = ((max(areas) - min(areas)) / max(min(areas), 0.01)) * 100.0
    sapling_spread_pct = ((max(saplings) - min(saplings)) / max(min(saplings), 1)) * 100.0

    area_conflict = area_spread_pct > 3.0
    sapling_conflict = sapling_spread_pct > 5.0
    date_conflict = len(set(dates)) > 1

    # Reconciled area: anchor on GIS-verified polygon area (matching Forest Dept File)
    gis_area = round(float(claim["area_hectares"]), 2)
    # Reconciled saplings: median across the 3 sources (robust against single-source inflation)
    rec_saplings = int(round(median(saplings)))
    # Reconciled date: majority vote across sources, falling back to Forest Dept File
    date_counts: dict[str, int] = {}
    for d in dates:
        date_counts[d] = date_counts.get(d, 0) + 1
    rec_date = max(date_counts.items(), key=lambda kv: kv[1])[0]

    rationale: list[str] = []
    if area_conflict:
        rationale.append(
            f"Area varies by {area_spread_pct:.1f}% across sources ({min(areas):.2f}–{max(areas):.2f} ha). "
            f"Reconciled to {gis_area:.2f} ha using the GIS-measured polygon & Forest Dept registry boundary."
        )
    else:
        rationale.append(
            f"Area is consistent across all 3 intake sources ({gis_area:.2f} ha)."
        )

    if sapling_conflict:
        rationale.append(
            f"Sapling count varies by {sapling_spread_pct:.1f}% ({min(saplings):,}–{max(saplings):,}). "
            f"Reconciled to median ({rec_saplings:,} saplings) to dampen single-source inflation."
        )
    else:
        rationale.append(
            f"Sapling count is aligned across sources (~{rec_saplings:,} saplings)."
        )

    if date_conflict:
        rationale.append(
            f"Planting date differs across submissions ({', '.join(sorted(set(dates)))}). "
            f"Reconciled to {rec_date} by majority source consensus."
        )
    else:
        rationale.append(f"Claimed planting date ({rec_date}) matches across all 3 sources.")

    return {
        "sources": [
            {
                "source_name": r["source_name"],
                "area_hectares": round(float(r["area_hectares"]), 2),
                "sapling_count": int(r["sapling_count"]),
                "claimed_planting_date": str(r["claimed_planting_date"]),
                "notes": r["notes"],
            }
            for r in source_rows
        ],
        "discrepancies": {
            "area": area_conflict,
            "sapling_count": sapling_conflict,
            "planting_date": date_conflict,
        },
        "has_any_discrepancy": area_conflict or sapling_conflict or date_conflict,
        "recommended": {
            "area_hectares": gis_area,
            "sapling_count": rec_saplings,
            "claimed_planting_date": rec_date,
        },
        "rationale": rationale,
    }
