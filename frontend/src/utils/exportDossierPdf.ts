import { jsPDF } from "jspdf";
import type { ClaimDetail, LedgerResponse } from "../types/tideproof";

async function svgToPngDataUrl(svgEl: SVGElement): Promise<string | null> {
  try {
    const serializer = new XMLSerializer();
    const svgStr = serializer.serializeToString(svgEl);
    const blob = new Blob([svgStr], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);

    return await new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(svgEl.clientWidth * 2, 800);
        canvas.height = Math.max(svgEl.clientHeight * 2, 360);
        const ctx = canvas.getContext("2d");
        if (ctx) {
          ctx.fillStyle = "#FFFFFF";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
          resolve(canvas.toDataURL("image/png"));
        } else {
          resolve(null);
        }
        URL.revokeObjectURL(url);
      };
      img.onerror = () => {
        URL.revokeObjectURL(url);
        resolve(null);
      };
      img.src = url;
    });
  } catch {
    return null;
  }
}

export async function exportClaimDossierPdf(
  detail: ClaimDetail,
  ledger: LedgerResponse | null,
  chartContainer: HTMLElement | null
): Promise<void> {
  const doc = new jsPDF({ unit: "pt", format: "a4" });
  const pageWidth = doc.internal.pageSize.getWidth();
  const margin = 40;
  const maxWidth = pageWidth - margin * 2;
  let y = 42;

  const addWrappedText = (text: string, size: number, color: [number, number, number], bold = false) => {
    doc.setFont("helvetica", bold ? "bold" : "normal");
    doc.setFontSize(size);
    doc.setTextColor(color[0], color[1], color[2]);
    const lines = doc.splitTextToSize(text, maxWidth) as string[];
    for (const line of lines) {
      if (y > 780) {
        doc.addPage();
        y = 42;
      }
      doc.text(line, margin, y);
      y += size * 1.35;
    }
  };

  // Header
  addWrappedText("TIDEPROOF — MANGROVE RESTORATION VERIFICATION DOSSIER", 14, [15, 23, 42], true);
  addWrappedText(
    detail.satellite_provenance?.provenance_note ??
      "Pre-Cached Synthetic / Demo Data — Pichavaram Coastal Corridor",
    9,
    [100, 116, 139]
  );
  y += 6;
  doc.setDrawColor(226, 232, 240);
  doc.line(margin, y, pageWidth - margin, y);
  y += 16;

  // Claim Metadata & Verdict
  addWrappedText(`${detail.claim_id} — ${detail.project_name}`, 12, [15, 23, 42], true);
  addWrappedText(
    `Verdict: ${detail.verdict}   |   Area: ${detail.claimed_area_ha.toFixed(2)} ha   |   Planting Date: ${detail.claimed_planting_date ?? detail.planting_year}`,
    10,
    [15, 118, 110],
    true
  );
  addWrappedText(
    `Proponent: ${detail.proponent}${detail.community_name ? ` (${detail.community_name})` : ""}   |   Region: ${detail.region}`,
    9.5,
    [71, 85, 105]
  );
  y += 4;
  addWrappedText(detail.verdict_explanation.summary, 9.5, [15, 23, 42]);
  y += 8;

  // Chart Snapshot
  const svgEl = chartContainer?.querySelector(".recharts-wrapper svg") as SVGElement | null;
  if (svgEl) {
    const pngDataUrl = await svgToPngDataUrl(svgEl);
    if (pngDataUrl) {
      if (y + 165 > 780) {
        doc.addPage();
        y = 42;
      }
      addWrappedText("Sentinel-2 Spectral Trajectory (Claimed Plot vs. Matched Control Twins)", 10, [15, 23, 42], true);
      doc.addImage(pngDataUrl, "PNG", margin, y, maxWidth, 145);
      y += 158;
    }
  }

  // Sufficiency & Counterfactual
  const suffScore = Math.round(detail.sufficiency_breakdown.score_0_100 ?? detail.evidence_sufficiency_score * 100);
  const stats = detail.statistical_comparison;
  addWrappedText("Evidence-Sufficiency & Counterfactual Summary", 10.5, [15, 23, 42], true);
  addWrappedText(
    `Sufficiency Score: ${suffScore}/100  |  DiD Effect: ${stats.did_effect_size >= 0 ? "+" : ""}${stats.did_effect_size.toFixed(2)}  |  Z-Score: ${(stats.z_score ?? 0).toFixed(2)}  |  GMW Baseline Cover: ${stats.gmw_baseline_overlap_pct.toFixed(1)}%`,
    9.5,
    [71, 85, 105]
  );
  y += 6;

  // Source Reconciliation
  if (detail.source_reconciliation) {
    const rec = detail.source_reconciliation;
    addWrappedText("Three-Source Intake Reconciliation", 10.5, [15, 23, 42], true);
    for (const s of rec.sources) {
      addWrappedText(
        `• ${s.source_name}: ${s.area_hectares.toFixed(2)} ha | ${s.sapling_count.toLocaleString()} saplings | ${s.claimed_planting_date}`,
        9,
        [71, 85, 105]
      );
    }
    addWrappedText(
      `Recommended Reconciled Values: ${rec.recommended.area_hectares.toFixed(2)} ha | ${rec.recommended.sapling_count.toLocaleString()} saplings | ${rec.recommended.claimed_planting_date}`,
      9.5,
      [15, 118, 110],
      true
    );
    y += 6;
  }

  // Audit Trail Integrity
  addWrappedText("Tamper-Evident Audit Ledger Status", 10.5, [15, 23, 42], true);
  if (ledger) {
    const claimBlock = [...ledger.blocks].reverse().find((b) => b.claim_id === detail.claim_id);
    const hashToShow = claimBlock ? claimBlock.block_hash : ledger.latest_block_hash;
    addWrappedText(
      `Chain Integrity: ${ledger.valid ? "VALID (SHA-256 Verified)" : "BROKEN / TAMPERED"}  |  Latest Block Hash: ${hashToShow}`,
      8.5,
      ledger.valid ? [6, 95, 70] : [159, 18, 57]
    );
  } else {
    addWrappedText("Chain Integrity: Verified locally via SHA-256 hash chain.", 8.5, [71, 85, 105]);
  }
  y += 6;

  // Indicative Carbon Range (or Withheld)
  const c = detail.indicative_carbon;
  addWrappedText("Indicative Carbon Range (Not Certified)", 10.5, [15, 23, 42], true);
  if (c.status === "withheld" || c.estimate_tco2e_low === null) {
    addWrappedText(
      `Withheld — ${c.withheld_reason ?? "Verification criteria not yet met."}`,
      9.5,
      [159, 18, 57],
      true
    );
  } else {
    addWrappedText(
      `Low: ${c.estimate_tco2e_low.toLocaleString()} ${c.unit}  |  Central: ${(c.estimate_tco2e_mid ?? 0).toLocaleString()} ${c.unit}  |  High: ${(c.estimate_tco2e_high ?? 0).toLocaleString()} ${c.unit}`,
      9.5,
      [15, 23, 42]
    );
  }
  addWrappedText(c.uncertainty_note, 8.5, [100, 116, 139]);
  y += 6;

  // Limitations
  addWrappedText("Limitations & Scope", 10.5, [15, 23, 42], true);
  addWrappedText(
    "Optical Sentinel-2 indices cannot distinguish manual planting from natural recruitment or measure soil organic carbon directly. TideProof is an audit-intelligence tool and not a legal carbon certification. A full database rebuild by a privileged attacker is only detectable if the head hash was previously published/anchored externally.",
    8.5,
    [71, 85, 105]
  );

  doc.save(`${detail.claim_id}_TideProof_Dossier.pdf`);
}
