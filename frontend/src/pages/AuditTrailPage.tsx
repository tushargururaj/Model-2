import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  Anchor,
  AlertOctagon,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import {
  fetchLedger,
  resetLedger,
  simulateLedgerTamper,
  verifyLedger,
} from "../api/client";
import type { LedgerResponse, UserRole } from "../types/tideproof";

interface AuditTrailPageProps {
  userRole: UserRole;
  ledgerVersion: number;
}

function truncateHash(h: string): string {
  if (h.length <= 18) return h;
  return `${h.slice(0, 10)}...${h.slice(-8)}`;
}

export function AuditTrailPage({ userRole, ledgerVersion }: AuditTrailPageProps) {
  const isAuditor = userRole === "field_auditor" || userRole === "admin";
  const [ledger, setLedger] = useState<LedgerResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expandedBlock, setExpandedBlock] = useState<number | null>(null);
  const [copiedHash, setCopiedHash] = useState<string | null>(null);
  const [anchoredHash, setAnchoredHash] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState<string>("");

  useEffect(() => {
    const controller = new AbortController();
    fetchLedger(controller.signal)
      .then((res) => {
        setLedger(res);
        setError(null);
      })
      .catch((err) => {
        if (err instanceof Error && err.name === "AbortError") return;
        setError(err instanceof Error ? err.message : "Failed to load audit ledger");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [ledgerVersion]);

  const handleAction = async (
    label: string,
    fn: () => Promise<LedgerResponse>
  ) => {
    try {
      setBusyAction(label);
      const res = await fn();
      setLedger(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed: ${label}`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleCopy = (hash: string) => {
    navigator.clipboard?.writeText(hash);
    setCopiedHash(hash);
    window.setTimeout(() => setCopiedHash(null), 1500);
  };

  const handleCopyAndAnchorHead = () => {
    if (!ledger?.latest_block_hash) return;
    navigator.clipboard?.writeText(ledger.latest_block_hash);
    setAnchoredHash(ledger.latest_block_hash);
    setCopiedHash(ledger.latest_block_hash);
    window.setTimeout(() => setCopiedHash(null), 1500);
  };

  return (
    <div className="max-w-7xl mx-auto px-6 py-6 space-y-6">
      {/* Header & Controls */}
      <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-base font-semibold text-[#0F172A]">
              Tamper-Evident Audit Trail (Local SHA-256 Hash Chain)
            </h1>
            {ledger && (
              <span
                className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                  ledger.valid
                    ? "bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]"
                    : "bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]"
                }`}
              >
                {ledger.valid ? (
                  <>
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>
                      {ledger.anchor_status === "matched"
                        ? "Chain & Anchored Head Verified"
                        : "Chain Integrity Verified"}
                    </span>
                  </>
                ) : (
                  <>
                    <AlertOctagon className="w-3.5 h-3.5" />
                    <span>
                      {ledger.anchor_status === "mismatch"
                        ? "Anchored Head Mismatch (Possible Full Rewrite)"
                        : `Tampering Detected (${ledger.broken_block_indices.length} broken blocks)`}
                    </span>
                  </>
                )}
              </span>
            )}
          </div>
          <p className="text-xs text-[#64748B] mt-1">
            Every claim registration and verification event is chained with{" "}
            <span className="font-mono-code">SHA256(previous_hash + payload + timestamp + role)</span>{" "}
            in local SQLite.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={busyAction !== null}
            onClick={() => handleAction("verify", () => verifyLedger(anchoredHash))}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium transition-colors cursor-pointer disabled:opacity-50"
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>Verify Integrity</span>
          </button>
          <button
            type="button"
            disabled={busyAction !== null || !isAuditor}
            title={isAuditor ? "Simulate unauthorized edit" : "Restricted to Field Auditor role"}
            onClick={() => handleAction("tamper", () => simulateLedgerTamper(3))}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-[#FFF1F2] hover:bg-[#FFE4E6] border border-[#FECDD3] text-[#9F1239] text-xs font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <AlertOctagon className="w-3.5 h-3.5" />
            <span>Simulate Tampering</span>
          </button>
          <button
            type="button"
            disabled={busyAction !== null || !isAuditor}
            title={isAuditor ? "Restore valid hash chain" : "Restricted to Field Auditor role"}
            onClick={() => handleAction("reset", resetLedger)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md bg-white hover:bg-[#F1F5F9] border border-[#CBD5E1] text-[#0F172A] text-xs font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            <span>Reset Demo Chain</span>
          </button>
        </div>
      </section>

      {/* Publish Head Hash & External Anchor Verification Card */}
      {ledger && (
        <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 flex flex-col md:flex-row items-start md:items-center justify-between gap-5">
          <div className="flex items-center gap-4">
            <div className="p-2 bg-white border border-[#E2E8F0] rounded-md shrink-0">
              <QRCodeSVG value={ledger.latest_block_hash} size={80} level="M" />
            </div>
            <div className="space-y-1.5 min-w-0">
              <div className="flex items-center gap-2">
                <Anchor className="w-4 h-4 text-[#0F766E]" />
                <h2 className="text-sm font-semibold text-[#0F172A]">
                  Publish Head Hash (External Anchor)
                </h2>
              </div>
              <p className="text-xs text-[#64748B] leading-relaxed">
                Publishing or anchoring the latest head hash externally allows detection of a full
                privileged database rebuild.
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono-code text-xs text-[#0F172A] bg-[#F8FAFC] border border-[#E2E8F0] px-2.5 py-1 rounded break-all">
                  {ledger.latest_block_hash}
                </span>
                <button
                  type="button"
                  onClick={handleCopyAndAnchorHead}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded border border-[#CBD5E1] bg-white hover:bg-[#F1F5F9] text-xs font-medium text-[#0F172A] cursor-pointer"
                >
                  {copiedHash === ledger.latest_block_hash ? (
                    <Check className="w-3.5 h-3.5 text-[#0F766E]" />
                  ) : (
                    <Copy className="w-3.5 h-3.5 text-[#475569]" />
                  )}
                  <span>Copy / Anchor Current Head</span>
                </button>
              </div>
            </div>
          </div>

          <div className="w-full md:w-80 space-y-1.5 shrink-0">
            <label htmlFor="anchored-hash-input" className="text-xs font-medium text-[#475569] block">
              Anchored Hash (Optional Verification Input)
            </label>
            <input
              id="anchored-hash-input"
              type="text"
              value={anchoredHash}
              onChange={(e) => setAnchoredHash(e.target.value)}
              placeholder="Paste published SHA-256 head hash..."
              className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] bg-white text-xs font-mono-code text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
            />
          </div>
        </section>
      )}

      {error && (
        <div className="p-4 rounded-lg bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239]">
          {error}
        </div>
      )}

      {loading && !ledger ? (
        <div className="bg-white border border-[#E2E8F0] rounded-lg p-8 text-sm text-[#64748B]">
          Loading SHA-256 audit ledger...
        </div>
      ) : (
        <div className="space-y-3">
          <div className="bg-white border border-[#E2E8F0] rounded-lg px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <span className="text-xs font-medium text-[#475569] tabular-nums">
              Showing{" "}
              {
                (ledger?.blocks ?? []).filter((b) => {
                  const q = searchQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    b.claim_id.toLowerCase().includes(q) ||
                    b.action.toLowerCase().includes(q) ||
                    b.editor_role.toLowerCase().includes(q)
                  );
                }).length
              }{" "}
              of {ledger?.total_blocks ?? 0} blocks
            </span>
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter by claim ID, action, or actor..."
              aria-label="Filter audit ledger blocks"
              className="w-full sm:w-72 px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
            />
          </div>

          {[...(ledger?.blocks ?? [])]
            .reverse()
            .filter((b) => {
              const q = searchQuery.trim().toLowerCase();
              if (!q) return true;
              return (
                b.claim_id.toLowerCase().includes(q) ||
                b.action.toLowerCase().includes(q) ||
                b.editor_role.toLowerCase().includes(q)
              );
            })
            .map((blk) => {
            const isExpanded = expandedBlock === blk.block_index;
            const broken = !blk.is_valid;

            return (
              <div
                key={blk.block_index}
                className={`rounded-lg border p-4 transition-colors ${
                  broken
                    ? "bg-[#FFF1F2] border-[#FDA4AF]"
                    : "bg-white border-[#E2E8F0]"
                }`}
              >
                <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-3">
                    <span
                      className={`font-mono-code text-xs font-semibold px-2 py-0.5 rounded border tabular-nums ${
                        broken
                          ? "bg-white border-[#FECDD3] text-[#9F1239]"
                          : "bg-[#F8FAFC] border-[#E2E8F0] text-[#0F172A]"
                      }`}
                    >
                      Block #{blk.block_index}
                    </span>
                    <span className="font-mono-code text-xs font-medium text-[#0F766E]">
                      {blk.claim_id}
                    </span>
                    <span className="text-xs font-medium text-[#0F172A]">{blk.action}</span>
                    <span className="text-xs text-[#64748B]">
                      by {blk.editor_role} · {blk.timestamp}
                    </span>
                    {blk.is_tampered_origin && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[#9F1239] text-white">
                        TAMPERED PAYLOAD
                      </span>
                    )}
                    {broken && !blk.is_tampered_origin && (
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-[#FFE4E6] text-[#9F1239] border border-[#FECDD3]">
                        DOWNSTREAM HASH MISMATCH
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <span className="font-mono-code text-xs text-[#475569] bg-[#F8FAFC] border border-[#E2E8F0] px-2 py-1 rounded">
                      {truncateHash(blk.block_hash)}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleCopy(blk.block_hash)}
                      className="p-1.5 rounded border border-[#E2E8F0] bg-white hover:bg-[#F1F5F9] text-[#475569] cursor-pointer"
                      title="Copy full SHA-256 hash"
                    >
                      {copiedHash === blk.block_hash ? (
                        <Check className="w-3.5 h-3.5 text-[#0F766E]" />
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedBlock(isExpanded ? null : blk.block_index)
                      }
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-[#E2E8F0] bg-white hover:bg-[#F1F5F9] text-xs text-[#475569] cursor-pointer"
                    >
                      {isExpanded ? (
                        <ChevronDown className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5" />
                      )}
                      <span>Payload</span>
                    </button>
                  </div>
                </div>

                {broken && (
                  <div className="mt-3 pt-3 border-t border-[#FECDD3] grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] font-mono-code text-[#9F1239]">
                    <div className="truncate">
                      <span className="font-semibold">Stored Hash:   </span>
                      {blk.block_hash}
                    </div>
                    <div className="truncate">
                      <span className="font-semibold">Expected Hash: </span>
                      {blk.expected_hash}
                    </div>
                  </div>
                )}

                {isExpanded && (
                  <pre className="mt-3 p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] text-xs font-mono-code text-[#0F172A] overflow-x-auto">
                    {JSON.stringify(blk.payload, null, 2)}
                  </pre>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
