import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  ClipboardList,
  Clock,
  FileText,
  History,
  MapPin,
  MessageSquare,
  PlusCircle,
  RefreshCw,
  User,
} from "lucide-react";
import {
  createCommunityClaim,
  fetchAuthorizedEvidenceBlobUrl,
  fetchCommunityDashboard,
  submitCommunityEvidence,
  updateOwnProfile,
  uploadEvidencePhotos,
} from "../api/client";
import type {
  AuthUser,
  ClaimDetail,
  CommunityDashboardResponse,
  EvidenceUploadItem,
} from "../types/tideproof";
import { VerdictPill } from "../components/VerdictPill";
import {
  PlantationPolygonMap,
  type GeoJsonPolygonOutput,
} from "../components/PlantationPolygonMap";

interface CommunityPortalPageProps {
  user: AuthUser;
  onUserUpdated: (user: AuthUser) => void;
}

type CommunityTab = "claims" | "submit" | "requests" | "history" | "profile";

function OfficialDecisionBadge({ decision }: { decision?: string | null }) {
  if (!decision) {
    return (
      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#F8FAFC] border border-[#E2E8F0] text-[#64748B]">
        Pending Official Review
      </span>
    );
  }
  const styles: Record<string, string> = {
    APPROVED_CONSISTENT: "bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]",
    REJECTED_CONTRADICTED: "bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]",
    NEEDS_ADDITIONAL_EVIDENCE: "bg-[#FFFBEB] border-[#FDE68A] text-[#92400E]",
    ESCALATED_DISPUTED: "bg-[#F5F3FF] border-[#DDD6FE] text-[#5B21B6]",
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium border ${
        styles[decision] ?? "bg-[#F8FAFC] border-[#E2E8F0] text-[#475569]"
      }`}
    >
      {decision.replace(/_/g, " ")}
    </span>
  );
}

function AuthorizedEvidenceThumb({ item }: { item: EvidenceUploadItem }) {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    fetchAuthorizedEvidenceBlobUrl(item.file_url)
      .then((url) => {
        createdUrl = url;
        if (active) setBlobUrl(url);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [item.file_url]);

  if (failed) {
    return (
      <div className="h-24 rounded border border-[#E2E8F0] bg-[#F8FAFC] flex items-center justify-center text-[11px] text-[#64748B]">
        Image unavailable
      </div>
    );
  }
  if (!blobUrl) {
    return (
      <div className="h-24 rounded border border-[#E2E8F0] bg-[#F8FAFC] flex items-center justify-center text-[11px] text-[#64748B]">
        Loading...
      </div>
    );
  }
  return (
    <img
      src={blobUrl}
      alt={item.caption || item.original_filename}
      className="h-24 w-full object-cover rounded border border-[#E2E8F0]"
    />
  );
}

export function CommunityPortalPage({ user, onUserUpdated }: CommunityPortalPageProps) {
  const [activeTab, setActiveTab] = useState<CommunityTab>("claims");
  const [dashboard, setDashboard] = useState<CommunityDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [selectedClaim, setSelectedClaim] = useState<ClaimDetail | null>(null);

  // New claim submission state
  const [siteName, setSiteName] = useState("");
  const [communityName, setCommunityName] = useState(user.organization);
  const [region, setRegion] = useState("Pichavaram Estuary");
  const [plantingDate, setPlantingDate] = useState("2026-06-15");
  const [areaHa, setAreaHa] = useState("4.5");
  const [saplingCount, setSaplingCount] = useState("7200");
  const [species, setSpecies] = useState("Rhizophora mucronata / Avicennia marina");
  const [plantingMethod, setPlantingMethod] = useState("Canal-bank & intertidal outplanting");
  const [centerLon, setCenterLon] = useState("79.7845");
  const [centerLat, setCenterLat] = useState("11.4235");
  const [drawnPolygon, setDrawnPolygon] = useState<GeoJsonPolygonOutput | null>(null);
  const [drawnPointCount, setDrawnPointCount] = useState(0);
  const [customGeoJson, setCustomGeoJson] = useState("");
  const [useCustomGeoJson, setUseCustomGeoJson] = useState(false);
  const [communityNotes, setCommunityNotes] = useState("");
  const [newClaimFiles, setNewClaimFiles] = useState<File[]>([]);
  const [submittingClaim, setSubmittingClaim] = useState(false);

  // Evidence submission on existing claim
  const [evClaimId, setEvClaimId] = useState("");
  const [evPhotoCount, setEvPhotoCount] = useState(3);
  const [evSaplingCount, setEvSaplingCount] = useState("");
  const [evNotes, setEvNotes] = useState("");
  const [evFiles, setEvFiles] = useState<File[]>([]);
  const [evCaption, setEvCaption] = useState("");
  const [submittingEvidence, setSubmittingEvidence] = useState(false);

  // Profile form state
  const [profileName, setProfileName] = useState(user.display_name);
  const [profileEmail, setProfileEmail] = useState(user.email ?? "");
  const [savingProfile, setSavingProfile] = useState(false);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      const res = await fetchCommunityDashboard();
      setDashboard(res);
      setError(null);
      if (res.claims.length > 0) {
        setSelectedClaim((prev) =>
          prev
            ? res.claims.find((c) => c.claim_id === prev.claim_id) ?? res.claims[0]
            : res.claims[0]
        );
        setEvClaimId((prev) => prev || res.claims[0].claim_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load community dashboard");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadDashboard();
  }, []);

  const handleSubmitClaim = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setSubmittingClaim(true);
      setError(null);
      setToast(null);

      let parsedGeometry: Record<string, unknown> | undefined;
      if (useCustomGeoJson && customGeoJson.trim()) {
        parsedGeometry = JSON.parse(customGeoJson.trim()) as Record<string, unknown>;
      } else if (drawnPolygon) {
        parsedGeometry = drawnPolygon as unknown as Record<string, unknown>;
      } else if (drawnPointCount > 0) {
        setError(
          "Please finish drawing your plantation polygon (at least 3 vertices and click Finish Polygon), or click Clear to submit using center coordinates."
        );
        setSubmittingClaim(false);
        return;
      }

      const created = await createCommunityClaim({
        site_name: siteName,
        community_name: communityName,
        region,
        claimed_planting_date: plantingDate,
        area_hectares: Number(areaHa),
        sapling_count: Number(saplingCount),
        species,
        planting_method: plantingMethod,
        community_notes: communityNotes,
        ...(parsedGeometry
          ? { geometry: parsedGeometry }
          : { center_lon: Number(centerLon), center_lat: Number(centerLat) }),
      });

      if (newClaimFiles.length > 0) {
        await uploadEvidencePhotos(
          created.claim_id,
          newClaimFiles,
          `Initial plantation evidence for ${siteName}`
        );
      }

      setToast(`Claim ${created.claim_id} submitted and signed to audit block #${created.ledger_block.block_index}.`);
      setSiteName("");
      setCommunityNotes("");
      setCustomGeoJson("");
      setDrawnPolygon(null);
      setDrawnPointCount(0);
      setNewClaimFiles([]);
      await loadDashboard();
      setActiveTab("claims");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit claim");
    } finally {
      setSubmittingClaim(false);
    }
  };

  const handleSubmitEvidence = async (e: FormEvent) => {
    e.preventDefault();
    if (!evClaimId) return;
    try {
      setSubmittingEvidence(true);
      setError(null);
      setToast(null);

      if (evFiles.length > 0) {
        await uploadEvidencePhotos(evClaimId, evFiles, evCaption || evNotes);
      }
      const photoTotal = Math.max(evPhotoCount, evFiles.length || 1);
      const res = await submitCommunityEvidence(evClaimId, {
        photo_count: photoTotal,
        sapling_count: evSaplingCount ? Number(evSaplingCount) : undefined,
        survival_notes: evNotes,
      });

      setToast(`Evidence recorded for ${evClaimId} on audit block #${res.ledger_block.block_index}.`);
      setEvNotes("");
      setEvCaption("");
      setEvSaplingCount("");
      setEvFiles([]);
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit evidence");
    } finally {
      setSubmittingEvidence(false);
    }
  };

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setSavingProfile(true);
      setError(null);
      const res = await updateOwnProfile({
        display_name: profileName,
        email: profileEmail || undefined,
      });
      onUserUpdated(res.user);
      setToast("Personal profile updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update profile");
    } finally {
      setSavingProfile(false);
    }
  };

  const openRequestsCount =
    dashboard?.evidence_requests.filter((r) => r.status === "OPEN").length ?? 0;

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Top Summary Banner */}
      <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg font-semibold text-[#0F172A]">
              Community Restoration Workspace
            </h1>
            <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-[#F0FDFA] border border-[#99F6E4] text-[#0F766E]">
              {user.organization}
            </span>
          </div>
          <p className="text-xs text-[#64748B] mt-1">
            Submit mangrove plantation claims, upload field photographs, track verification progress, and respond to verifier evidence requests.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void loadDashboard()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-[#E2E8F0] bg-white hover:bg-[#F1F5F9] text-xs font-medium text-[#475569] cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("submit")}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer"
          >
            <PlusCircle className="w-3.5 h-3.5" />
            <span>New Plantation Claim</span>
          </button>
        </div>
      </section>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-1.5 border-b border-[#E2E8F0] pb-2">
        {(
          [
            { id: "claims", label: `My Claims (${dashboard?.claims.length ?? 0})`, icon: ClipboardList },
            { id: "submit", label: "Submit Claim & Evidence", icon: PlusCircle },
            { id: "requests", label: `Evidence Requests (${openRequestsCount} open)`, icon: MessageSquare },
            { id: "history", label: "Previous Submissions", icon: History },
            { id: "profile", label: "Personal Profile", icon: User },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                active
                  ? "bg-[#F0FDFA] text-[#0F766E] border border-[#0F766E]/30"
                  : "bg-white text-[#475569] border border-[#E2E8F0] hover:bg-[#F1F5F9]"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {toast && (
        <div
          role="status"
          className="p-3.5 rounded-md bg-[#ECFDF5] border border-[#A7F3D0] text-xs text-[#065F46] flex items-center gap-2"
        >
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="p-3.5 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && !dashboard ? (
        <div className="bg-white border border-[#E2E8F0] rounded-lg p-8 text-sm text-[#64748B]">
          Loading your organization&apos;s claims and submissions...
        </div>
      ) : (
        <>
          {/* TAB 1: VIEW SUBMITTED CLAIMS & TRACK PROGRESS */}
          {activeTab === "claims" && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="space-y-3">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
                  Authorized Organization Claims
                </h2>
                {dashboard?.claims.length === 0 ? (
                  <div className="bg-white border border-[#E2E8F0] rounded-lg p-5 text-xs text-[#64748B] space-y-2">
                    <p>No mangrove plantation claims found for {user.organization}.</p>
                    <button
                      type="button"
                      onClick={() => setActiveTab("submit")}
                      className="text-[#0F766E] font-medium hover:underline cursor-pointer"
                    >
                      Submit your first plantation claim →
                    </button>
                  </div>
                ) : (
                  dashboard?.claims.map((c) => {
                    const isSel = selectedClaim?.claim_id === c.claim_id;
                    return (
                      <button
                        key={c.claim_id}
                        type="button"
                        onClick={() => {
                          setSelectedClaim(c);
                          setEvClaimId(c.claim_id);
                        }}
                        className={`w-full text-left p-4 rounded-lg border transition-colors cursor-pointer space-y-2 ${
                          isSel
                            ? "bg-[#F0FDFA] border-[#0F766E]"
                            : "bg-white border-[#E2E8F0] hover:bg-[#F8FAFC]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono-code text-xs font-semibold text-[#0F766E]">
                            {c.claim_id}
                          </span>
                          <VerdictPill verdict={c.verdict} />
                        </div>
                        <p className="text-sm font-semibold text-[#0F172A]">{c.project_name}</p>
                        <div className="flex items-center justify-between text-xs text-[#64748B] tabular-nums">
                          <span>{c.claimed_area_ha.toFixed(2)} ha</span>
                          <span>Planted {c.claimed_planting_date ?? c.planting_year}</span>
                        </div>
                      </button>
                    );
                  })
                )}
              </div>

              {/* Selected Claim Progress, Feedback & Evidence Upload */}
              <div className="lg:col-span-2 space-y-5">
                {selectedClaim ? (
                  <>
                    <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 space-y-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono-code text-xs font-semibold text-[#0F766E]">
                              {selectedClaim.claim_id}
                            </span>
                            <span className="text-xs text-[#64748B]">· {selectedClaim.region}</span>
                          </div>
                          <h2 className="text-base font-semibold text-[#0F172A] mt-1">
                            {selectedClaim.project_name}
                          </h2>
                          <p className="text-xs text-[#475569]">
                            {selectedClaim.community_name} · {selectedClaim.proponent}
                          </p>
                        </div>
                        <div className="flex flex-col items-end gap-1.5">
                          <div className="flex items-center gap-1.5">
                            <span className="text-[11px] text-[#64748B]">Automated Diagnostic:</span>
                            <VerdictPill verdict={selectedClaim.verdict} />
                          </div>
                          <div className="flex items-center gap-1.5">
                            <span className="text-[11px] text-[#64748B]">Official Verifier Decision:</span>
                            <OfficialDecisionBadge
                              decision={selectedClaim.official_human_decision?.official_decision}
                            />
                          </div>
                        </div>
                      </div>

                      {/* Verification Progress Steps */}
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-3 border-t border-[#E2E8F0] text-xs">
                        <div className="p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0]">
                          <span className="text-[#64748B] block">Area / Centroid</span>
                          <span className="font-semibold text-[#0F172A] tabular-nums mt-0.5 block">
                            {selectedClaim.claimed_area_ha.toFixed(2)} ha
                          </span>
                          <span className="text-[11px] font-mono-code text-[#64748B]">
                            {selectedClaim.centroid[1].toFixed(4)}°N, {selectedClaim.centroid[0].toFixed(4)}°E
                          </span>
                        </div>
                        <div className="p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0]">
                          <span className="text-[#64748B] block">Sufficiency Score</span>
                          <span className="font-semibold text-[#0F172A] tabular-nums mt-0.5 block">
                            {Math.round(selectedClaim.evidence_sufficiency_score * 100)} / 100
                          </span>
                        </div>
                        <div className="p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0]">
                          <span className="text-[#64748B] block">Field Inspection</span>
                          <span className="font-semibold text-[#0F172A] mt-0.5 block">
                            {selectedClaim.workflow_state?.last_inspection_at
                              ? "Completed"
                              : selectedClaim.inspection_schedules?.length
                              ? selectedClaim.inspection_schedules[0].status
                              : "Not Scheduled"}
                          </span>
                        </div>
                        <div className="p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0]">
                          <span className="text-[#64748B] block">Uploaded Photos</span>
                          <span className="font-semibold text-[#0F172A] tabular-nums mt-0.5 block">
                            {selectedClaim.evidence_uploads?.length ?? 0} files
                          </span>
                        </div>
                      </div>

                      {/* Automated Diagnostic Summary vs Verifier Feedback */}
                      <div className="space-y-3 pt-2">
                        <div className="p-3.5 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] space-y-1">
                          <p className="text-xs font-semibold text-[#0F172A]">
                            Automated Verification Diagnostic Summary
                          </p>
                          <p className="text-xs text-[#475569] leading-relaxed">
                            {selectedClaim.verdict_explanation.summary}
                          </p>
                        </div>

                        {(selectedClaim.verification_decisions?.length ?? 0) > 0 && (
                          <div className="p-3.5 rounded-md bg-[#F0FDFA] border border-[#99F6E4] space-y-2">
                            <p className="text-xs font-semibold text-[#0F766E]">
                              Verifier Feedback &amp; Official Decisions
                            </p>
                            {selectedClaim.verification_decisions?.map((dec) => (
                              <div
                                key={dec.id}
                                className="p-2.5 rounded bg-white border border-[#E2E8F0] text-xs space-y-1"
                              >
                                <div className="flex items-center justify-between gap-2">
                                  <span className="font-medium text-[#0F172A]">
                                    {dec.author_display_name} ({dec.entry_kind})
                                  </span>
                                  <span className="text-[11px] text-[#64748B]">{dec.created_at}</span>
                                </div>
                                {dec.official_decision && (
                                  <OfficialDecisionBadge decision={dec.official_decision} />
                                )}
                                <p className="text-[#475569]">{dec.note}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </section>

                    {/* Upload Supporting Photographs & Evidence for this Claim */}
                    <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 space-y-4">
                      <div className="flex items-center gap-2">
                        <Camera className="w-4 h-4 text-[#0F766E]" />
                        <h3 className="text-sm font-semibold text-[#0F172A]">
                          Upload Supporting Evidence for {selectedClaim.claim_id}
                        </h3>
                      </div>

                      {(selectedClaim.evidence_uploads?.length ?? 0) > 0 && (
                        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                          {selectedClaim.evidence_uploads?.map((up) => (
                            <div key={up.id} className="space-y-1">
                              <AuthorizedEvidenceThumb item={up} />
                              <p className="text-[11px] font-medium text-[#0F172A] truncate">
                                {up.original_filename}
                              </p>
                              <p className="text-[10px] text-[#64748B] truncate">
                                {up.uploaded_at}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}

                      <form onSubmit={handleSubmitEvidence} className="space-y-3 pt-2 border-t border-[#E2E8F0]">
                        <div>
                          <label
                            htmlFor="ev-files-input"
                            className="block text-xs font-medium text-[#475569] mb-1"
                          >
                            Plantation Photographs (JPEG, PNG, WebP)
                          </label>
                          <input
                            id="ev-files-input"
                            type="file"
                            accept="image/jpeg,image/png,image/webp"
                            multiple
                            onChange={(e) => {
                              const list = Array.from(e.target.files ?? []);
                              setEvFiles(list);
                              if (list.length > 0) setEvPhotoCount(list.length);
                            }}
                            className="block w-full text-xs text-[#475569] file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-[#CBD5E1] file:bg-[#F8FAFC] file:text-xs file:font-medium file:text-[#0F172A] hover:file:bg-[#F1F5F9]"
                          />
                        </div>
                        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                          <div>
                            <label className="block text-xs font-medium text-[#475569] mb-1">
                              Photo Count
                            </label>
                            <input
                              type="number"
                              min={1}
                              max={500}
                              value={evPhotoCount}
                              onChange={(e) => setEvPhotoCount(Number(e.target.value))}
                              required
                              className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs tabular-nums"
                            />
                          </div>
                          <div>
                            <label className="block text-xs font-medium text-[#475569] mb-1">
                              Sapling Count (optional)
                            </label>
                            <input
                              type="number"
                              min={0}
                              value={evSaplingCount}
                              onChange={(e) => setEvSaplingCount(e.target.value)}
                              placeholder="e.g. 7200"
                              className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs tabular-nums"
                            />
                          </div>
                          <div>
                            <label className="block text-xs font-medium text-[#475569] mb-1">
                              Photo Caption
                            </label>
                            <input
                              type="text"
                              value={evCaption}
                              onChange={(e) => setEvCaption(e.target.value)}
                              placeholder="e.g. North bund saplings"
                              className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                            />
                          </div>
                        </div>
                        <div>
                          <label className="block text-xs font-medium text-[#475569] mb-1">
                            Field Survival &amp; Condition Notes
                          </label>
                          <textarea
                            rows={2}
                            value={evNotes}
                            onChange={(e) => setEvNotes(e.target.value)}
                            placeholder="Describe sapling survival rate, tidal conditions, and geotagged landmarks..."
                            required
                            minLength={3}
                            className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-xs"
                          />
                        </div>
                        <button
                          type="submit"
                          disabled={submittingEvidence}
                          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                        >
                          <Camera className="w-3.5 h-3.5" />
                          <span>
                            {submittingEvidence ? "Uploading & Signing..." : "Upload Evidence & Sign Block"}
                          </span>
                        </button>
                      </form>
                    </section>
                  </>
                ) : (
                  <div className="bg-white border border-[#E2E8F0] rounded-lg p-8 text-xs text-[#64748B]">
                    Select a claim from the left to view progress, verification results, and upload evidence.
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: SUBMIT NEW MANGROVE PLANTATION CLAIM */}
          {activeTab === "submit" && (
            <section className="bg-white border border-[#E2E8F0] rounded-lg p-6 max-w-3xl space-y-5">
              <div>
                <h2 className="text-base font-semibold text-[#0F172A]">
                  Submit New Mangrove Plantation Claim
                </h2>
                <p className="text-xs text-[#64748B] mt-1">
                  Enter plantation location, restoration details, and optional site photographs. New claims are automatically checked against the GMW 2020 baseline and queued for verifier review.
                </p>
              </div>

              <form onSubmit={handleSubmitClaim} className="space-y-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="claim-site" className="block text-xs font-medium text-[#475569] mb-1">
                      Plantation Site Name
                    </label>
                    <input
                      id="claim-site"
                      type="text"
                      value={siteName}
                      onChange={(e) => setSiteName(e.target.value)}
                      placeholder="e.g. Killai East Creek Plot C"
                      required
                      minLength={3}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="claim-community" className="block text-xs font-medium text-[#475569] mb-1">
                      Community Group / SHG Name
                    </label>
                    <input
                      id="claim-community"
                      type="text"
                      value={communityName}
                      onChange={(e) => setCommunityName(e.target.value)}
                      required
                      minLength={2}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div>
                    <label htmlFor="claim-region" className="block text-xs font-medium text-[#475569] mb-1">
                      Estuary / Region
                    </label>
                    <input
                      id="claim-region"
                      type="text"
                      value={region}
                      onChange={(e) => setRegion(e.target.value)}
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="claim-date" className="block text-xs font-medium text-[#475569] mb-1">
                      Planting Date
                    </label>
                    <input
                      id="claim-date"
                      type="date"
                      value={plantingDate}
                      onChange={(e) => setPlantingDate(e.target.value)}
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="claim-area" className="block text-xs font-medium text-[#475569] mb-1">
                      Claimed Area (ha)
                    </label>
                    <input
                      id="claim-area"
                      type="number"
                      step="0.01"
                      min="0.05"
                      max="5000"
                      value={areaHa}
                      onChange={(e) => setAreaHa(e.target.value)}
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm tabular-nums"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div>
                    <label htmlFor="claim-saplings" className="block text-xs font-medium text-[#475569] mb-1">
                      Saplings Planted
                    </label>
                    <input
                      id="claim-saplings"
                      type="number"
                      min="0"
                      value={saplingCount}
                      onChange={(e) => setSaplingCount(e.target.value)}
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm tabular-nums"
                    />
                  </div>
                  <div>
                    <label htmlFor="claim-species" className="block text-xs font-medium text-[#475569] mb-1">
                      Mangrove Species
                    </label>
                    <input
                      id="claim-species"
                      type="text"
                      value={species}
                      onChange={(e) => setSpecies(e.target.value)}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                    />
                  </div>
                  <div>
                    <label htmlFor="claim-method" className="block text-xs font-medium text-[#475569] mb-1">
                      Planting Method
                    </label>
                    <input
                      id="claim-method"
                      type="text"
                      value={plantingMethod}
                      onChange={(e) => setPlantingMethod(e.target.value)}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                    />
                  </div>
                </div>

                {/* Location Coordinates or Custom GeoJSON */}
                <div className="p-4 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] space-y-3">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-semibold text-[#0F172A]">
                      <MapPin className="w-3.5 h-3.5 text-[#0F766E]" />
                      <span>Plantation Location (WGS84)</span>
                    </div>
                    <label className="inline-flex items-center gap-1.5 text-xs text-[#475569] cursor-pointer">
                      <input
                        type="checkbox"
                        checked={useCustomGeoJson}
                        onChange={(e) => setUseCustomGeoJson(e.target.checked)}
                        className="accent-[#0F766E]"
                      />
                      <span>Provide Custom GeoJSON Polygon</span>
                    </label>
                  </div>

                  {!useCustomGeoJson ? (
                    <div className="space-y-3">
                      <PlantationPolygonMap
                        initialCenter={[Number(centerLat) || 11.4235, Number(centerLon) || 79.7845]}
                        value={drawnPolygon}
                        onChange={(geojson, metrics) => {
                          setDrawnPointCount(metrics.pointCount);
                          setDrawnPolygon(geojson);
                          if (metrics.centroid) {
                            setCenterLon(metrics.centroid[0].toFixed(6));
                            setCenterLat(metrics.centroid[1].toFixed(6));
                          }
                          if (metrics.areaHectares >= 0.01) {
                            setAreaHa(metrics.areaHectares.toFixed(2));
                          }
                          if (geojson) {
                            setCustomGeoJson(JSON.stringify(geojson, null, 2));
                          } else if (metrics.pointCount === 0) {
                            setCustomGeoJson("");
                          }
                        }}
                      />

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-[#E2E8F0]">
                        <div>
                          <label htmlFor="claim-lon" className="block text-xs font-medium text-[#475569] mb-1">
                            Center Longitude (°E)
                          </label>
                          <input
                            id="claim-lon"
                            type="number"
                            step="0.000001"
                            value={centerLon}
                            onChange={(e) => setCenterLon(e.target.value)}
                            required
                            className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] bg-white text-sm font-mono-code tabular-nums"
                          />
                        </div>
                        <div>
                          <label htmlFor="claim-lat" className="block text-xs font-medium text-[#475569] mb-1">
                            Center Latitude (°N)
                          </label>
                          <input
                            id="claim-lat"
                            type="number"
                            step="0.000001"
                            value={centerLat}
                            onChange={(e) => setCenterLat(e.target.value)}
                            required
                            className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] bg-white text-sm font-mono-code tabular-nums"
                          />
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div>
                      <label htmlFor="claim-geojson" className="block text-xs font-medium text-[#475569] mb-1">
                        GeoJSON Polygon Geometry
                      </label>
                      <textarea
                        id="claim-geojson"
                        rows={4}
                        value={customGeoJson}
                        onChange={(e) => {
                          const raw = e.target.value;
                          setCustomGeoJson(raw);
                          try {
                            const parsed = JSON.parse(raw) as GeoJsonPolygonOutput;
                            if (parsed?.type === "Polygon" && Array.isArray(parsed.coordinates)) {
                              setDrawnPolygon(parsed);
                            }
                          } catch {
                            // wait until user completes valid JSON
                          }
                        }}
                        placeholder='{"type": "Polygon", "coordinates": [[[79.783, 11.422], [79.786, 11.422], [79.786, 11.425], [79.783, 11.425], [79.783, 11.422]]]}'
                        required
                        className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white font-mono-code text-xs"
                      />
                    </div>
                  )}
                </div>

                <div>
                  <label htmlFor="claim-notes" className="block text-xs font-medium text-[#475569] mb-1">
                    Plantation Notes &amp; Supporting Context
                  </label>
                  <textarea
                    id="claim-notes"
                    rows={3}
                    value={communityNotes}
                    onChange={(e) => setCommunityNotes(e.target.value)}
                    placeholder="Describe site preparation, hydrological channels, and village logbook references..."
                    required
                    minLength={5}
                    className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                  />
                </div>

                <div>
                  <label htmlFor="new-claim-photos" className="block text-xs font-medium text-[#475569] mb-1">
                    Supporting Plantation Photographs (optional, JPEG/PNG/WebP)
                  </label>
                  <input
                    id="new-claim-photos"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    multiple
                    onChange={(e) => setNewClaimFiles(Array.from(e.target.files ?? []))}
                    className="block w-full text-xs text-[#475569] file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border file:border-[#CBD5E1] file:bg-[#F8FAFC] file:text-xs file:font-medium file:text-[#0F172A]"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submittingClaim}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium cursor-pointer disabled:opacity-50"
                >
                  <FileText className="w-4 h-4" />
                  <span>{submittingClaim ? "Submitting Claim..." : "Submit Plantation Claim"}</span>
                </button>
              </form>
            </section>
          )}

          {/* TAB 3: ADDITIONAL EVIDENCE REQUESTS */}
          {activeTab === "requests" && (
            <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 space-y-4">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Additional Evidence Requests from Verifiers
              </h2>
              {dashboard?.evidence_requests.length === 0 ? (
                <p className="text-xs text-[#64748B]">
                  No additional evidence requests have been issued for your organization&apos;s claims.
                </p>
              ) : (
                <div className="space-y-3">
                  {dashboard?.evidence_requests.map((req) => (
                    <div
                      key={req.id}
                      className="p-4 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono-code text-xs font-semibold text-[#0F766E]">
                            {req.claim_code}
                          </span>
                          {req.project_name && (
                            <span className="text-xs font-medium text-[#0F172A]">
                              {req.project_name}
                            </span>
                          )}
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${
                              req.status === "OPEN"
                                ? "bg-[#FFFBEB] border-[#FDE68A] text-[#92400E]"
                                : req.status === "SUBMITTED"
                                ? "bg-[#F0FDFA] border-[#99F6E4] text-[#0F766E]"
                                : "bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]"
                            }`}
                          >
                            {req.status}
                          </span>
                        </div>
                        <p className="text-xs text-[#0F172A]">{req.request_note}</p>
                        <p className="text-[11px] text-[#64748B]">
                          Requested by {req.requested_by_display_name} · {req.created_at}
                        </p>
                      </div>

                      {req.status === "OPEN" && (
                        <button
                          type="button"
                          onClick={() => {
                            const found = dashboard.claims.find((c) => c.claim_id === req.claim_code);
                            if (found) setSelectedClaim(found);
                            setEvClaimId(req.claim_code);
                            setActiveTab("claims");
                          }}
                          className="px-3 py-1.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer shrink-0"
                        >
                          Upload Evidence
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          )}

          {/* TAB 4: PREVIOUS SUBMISSIONS */}
          {activeTab === "history" && (
            <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 space-y-5">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Submission &amp; Verification History
              </h2>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[#64748B]">
                      <th className="py-2.5 px-3 font-medium">Block</th>
                      <th className="py-2.5 px-3 font-medium">Claim ID</th>
                      <th className="py-2.5 px-3 font-medium">Event</th>
                      <th className="py-2.5 px-3 font-medium">Actor</th>
                      <th className="py-2.5 px-3 font-medium">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {dashboard?.submissions_history.length === 0 ? (
                      <tr>
                        <td colSpan={5} className="py-4 px-3 text-[#64748B]">
                          No submission history recorded yet.
                        </td>
                      </tr>
                    ) : (
                      dashboard?.submissions_history.map((item) => (
                        <tr key={item.block_index}>
                          <td className="py-2.5 px-3 font-mono-code tabular-nums">
                            #{item.block_index}
                          </td>
                          <td className="py-2.5 px-3 font-mono-code text-[#0F766E] font-medium">
                            {item.claim_id}
                          </td>
                          <td className="py-2.5 px-3 font-medium text-[#0F172A]">{item.action}</td>
                          <td className="py-2.5 px-3 text-[#475569]">{item.editor_role}</td>
                          <td className="py-2.5 px-3 text-[#64748B] tabular-nums">
                            <span className="inline-flex items-center gap-1">
                              <Clock className="w-3 h-3" />
                              {item.timestamp}
                            </span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {/* TAB 5: PERSONAL PROFILE */}
          {activeTab === "profile" && (
            <section className="bg-white border border-[#E2E8F0] rounded-lg p-6 max-w-2xl space-y-5">
              <div>
                <h2 className="text-base font-semibold text-[#0F172A]">Personal Profile</h2>
                <p className="text-xs text-[#64748B] mt-1">
                  Manage your account identity. Organization scope and role permissions are governed by platform administrators.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 p-4 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] text-xs">
                <div>
                  <span className="text-[#64748B] block">Username</span>
                  <span className="font-mono-code font-medium text-[#0F172A] mt-0.5 block">
                    {user.username}
                  </span>
                </div>
                <div>
                  <span className="text-[#64748B] block">Role</span>
                  <span className="font-medium text-[#0F766E] mt-0.5 block">Community Lead</span>
                </div>
                <div className="sm:col-span-2">
                  <span className="text-[#64748B] block">Authorized Organizations</span>
                  <span className="font-medium text-[#0F172A] mt-0.5 block">
                    {(user.authorized_organizations ?? [user.organization]).join(", ")}
                  </span>
                </div>
              </div>

              <form onSubmit={handleSaveProfile} className="space-y-4">
                <div>
                  <label htmlFor="prof-name" className="block text-xs font-medium text-[#475569] mb-1">
                    Display Name
                  </label>
                  <input
                    id="prof-name"
                    type="text"
                    value={profileName}
                    onChange={(e) => setProfileName(e.target.value)}
                    required
                    minLength={2}
                    className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                  />
                </div>
                <div>
                  <label htmlFor="prof-email" className="block text-xs font-medium text-[#475569] mb-1">
                    Email Address
                  </label>
                  <input
                    id="prof-email"
                    type="email"
                    value={profileEmail}
                    onChange={(e) => setProfileEmail(e.target.value)}
                    className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm"
                  />
                </div>
                <button
                  type="submit"
                  disabled={savingProfile}
                  className="px-4 py-2 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                >
                  {savingProfile ? "Saving..." : "Save Profile Changes"}
                </button>
              </form>
            </section>
          )}
        </>
      )}
    </div>
  );
}
