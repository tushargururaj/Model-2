import { useEffect, useState } from "react";
import {
  ChevronDown,
  FileCheck2,
  FlaskConical,
  ListChecks,
  LogOut,
  Map,
  Shield,
  ShieldCheck,
  User,
} from "lucide-react";
import {
  fetchCurrentUser,
  getStoredToken,
  setStoredToken,
} from "./api/client";
import type { AuthUser, UserRole } from "./types/tideproof";
import { PortalLandingPage } from "./components/PortalLandingPage";
import { CommunityPortalPage } from "./pages/CommunityPortalPage";
import { AdminPanelPage } from "./pages/AdminPanelPage";
import { IntelligenceMapPage } from "./pages/IntelligenceMapPage";
import { ClaimVerificationPage } from "./pages/ClaimVerificationPage";
import { AuditTrailPage } from "./pages/AuditTrailPage";
import { ValidationPage } from "./pages/ValidationPage";
import { AuditIntelligencePage } from "./pages/AuditIntelligencePage";

type NavTab = "map" | "verification" | "ledger" | "validation" | "audit" | "admin";

const ROLE_LABELS: Record<UserRole, string> = {
  community_lead: "Community Lead",
  field_auditor: "Verifier (Field Auditor)",
  carbon_buyer: "Carbon Buyer",
  admin: "Administrator",
};

export function App() {
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(true);
  const [userMenuOpen, setUserMenuOpen] = useState<boolean>(false);

  const [activeTab, setActiveTab] = useState<NavTab>("map");
  const [selectedClaimId, setSelectedClaimId] = useState<string>("CLM-2024-001");
  const [ledgerVersion, setLedgerVersion] = useState<number>(0);

  useEffect(() => {
    const token = getStoredToken();
    if (!token) {
      setAuthChecking(false);
      return;
    }
    fetchCurrentUser()
      .then((res) => setAuthUser(res.user))
      .catch(() => setStoredToken(null))
      .finally(() => setAuthChecking(false));
  }, []);

  const handleOpenVerification = (claimId: string) => {
    setSelectedClaimId(claimId);
    setActiveTab("verification");
  };

  const handleSignOut = () => {
    setStoredToken(null);
    setAuthUser(null);
    setUserMenuOpen(false);
    setActiveTab("map");
  };

  if (authChecking) {
    return (
      <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center text-sm text-[#64748B]">
        Verifying session...
      </div>
    );
  }

  if (!authUser) {
    return (
      <PortalLandingPage
        onSuccess={(user) => {
          setAuthUser(user);
          setActiveTab("map");
        }}
      />
    );
  }

  const isCommunityUser = authUser.role === "community_lead";
  const isAdmin = authUser.role === "admin";

  return (
    <div className="min-h-screen flex flex-col bg-[#F8FAFC] text-[#0F172A]">
      {/* Top Navigation Bar */}
      <header className="h-14 bg-white border-b border-[#E2E8F0] px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0 relative z-30">
        <div className="flex items-center gap-5 shrink-0 overflow-x-auto">
          <div className="flex items-center gap-2.5">
            <span className="w-2.5 h-2.5 rounded-full bg-[#0F766E]" />
            <span className="text-base font-semibold tracking-tight text-[#0F172A]">
              TideProof
            </span>
          </div>

          {isCommunityUser ? (
            <span className="px-2.5 py-1 rounded-md bg-[#F0FDFA] border border-[#99F6E4] text-xs font-medium text-[#0F766E]">
              Community / User Portal
            </span>
          ) : (
            <nav className="flex items-center gap-1" aria-label="Primary Navigation">
              <button
                type="button"
                onClick={() => setActiveTab("map")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === "map"
                    ? "bg-[#F0FDFA] text-[#0F766E]"
                    : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                }`}
              >
                <Map className="w-4 h-4 shrink-0" />
                <span>Intelligence Map</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("verification")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === "verification"
                    ? "bg-[#F0FDFA] text-[#0F766E]"
                    : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                }`}
              >
                <FileCheck2 className="w-4 h-4 shrink-0" />
                <span>Claim Verification</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("ledger")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === "ledger"
                    ? "bg-[#F0FDFA] text-[#0F766E]"
                    : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                }`}
              >
                <ShieldCheck className="w-4 h-4 shrink-0" />
                <span>Audit Trail</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("validation")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === "validation"
                    ? "bg-[#F0FDFA] text-[#0F766E]"
                    : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                }`}
              >
                <FlaskConical className="w-4 h-4 shrink-0" />
                <span>Validation</span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("audit")}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  activeTab === "audit"
                    ? "bg-[#F0FDFA] text-[#0F766E]"
                    : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                }`}
              >
                <ListChecks className="w-4 h-4 shrink-0" />
                <span>Inspection Planner</span>
              </button>
              {isAdmin && (
                <button
                  type="button"
                  onClick={() => setActiveTab("admin")}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                    activeTab === "admin"
                      ? "bg-[#F0FDFA] text-[#0F766E]"
                      : "text-[#475569] hover:text-[#0F172A] hover:bg-[#F1F5F9]"
                  }`}
                >
                  <Shield className="w-4 h-4 shrink-0" />
                  <span>Admin Console</span>
                </button>
              )}
            </nav>
          )}
        </div>

        {/* Right Side: Buyer Read-Only Badge + Account Menu */}
        <div className="flex items-center gap-2.5 shrink-0 relative">
          {authUser.role === "carbon_buyer" && (
            <span className="hidden lg:inline-block text-[11px] font-medium text-[#475569] bg-[#F8FAFC] border border-[#E2E8F0] px-2.5 py-1 rounded-md whitespace-nowrap">
              Read-Only Due-Diligence View
            </span>
          )}

          <button
            type="button"
            onClick={() => setUserMenuOpen((o) => !o)}
            className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md bg-[#F8FAFC] hover:bg-[#F1F5F9] border border-[#E2E8F0] text-xs cursor-pointer"
          >
            <User className="w-3.5 h-3.5 text-[#0F766E]" />
            <span className="font-medium text-[#0F172A] whitespace-nowrap">
              {authUser.display_name}
            </span>
            <span className="px-1.5 py-0.5 rounded bg-white border border-[#E2E8F0] text-[10px] font-medium text-[#475569] whitespace-nowrap">
              {ROLE_LABELS[authUser.role]}
            </span>
            <ChevronDown className="w-3.5 h-3.5 text-[#64748B]" />
          </button>

          {userMenuOpen && (
            <div className="absolute right-0 top-11 w-72 bg-white border border-[#E2E8F0] rounded-lg p-2.5 z-50 space-y-2">
              <div className="px-2 py-1.5 border-b border-[#E2E8F0] space-y-0.5">
                <p className="text-xs font-semibold text-[#0F172A]">{authUser.display_name}</p>
                <p className="text-[11px] text-[#475569]">{authUser.organization}</p>
                <p className="text-[11px] font-mono-code text-[#64748B]">
                  {authUser.username} · {ROLE_LABELS[authUser.role]}
                </p>
              </div>
              <button
                type="button"
                onClick={handleSignOut}
                className="w-full text-left px-2.5 py-1.5 rounded text-xs font-medium text-[#9F1239] hover:bg-[#FFF1F2] flex items-center gap-1.5 cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" />
                <span>Sign Out</span>
              </button>
            </div>
          )}
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1">
        {isCommunityUser ? (
          <CommunityPortalPage user={authUser} onUserUpdated={setAuthUser} />
        ) : (
          <>
            {activeTab === "map" && (
              <IntelligenceMapPage onOpenVerification={handleOpenVerification} />
            )}

            {activeTab === "verification" && (
              <ClaimVerificationPage
                selectedClaimId={selectedClaimId}
                onSelectClaim={setSelectedClaimId}
                userRole={authUser.role}
                onLedgerUpdated={() => setLedgerVersion((v) => v + 1)}
              />
            )}

            {activeTab === "ledger" && (
              <AuditTrailPage
                userRole={authUser.role}
                ledgerVersion={ledgerVersion}
              />
            )}

            {activeTab === "validation" && <ValidationPage />}

            {activeTab === "audit" && (
              <AuditIntelligencePage
                onOpenVerification={handleOpenVerification}
                userRole={authUser.role}
                onLedgerUpdated={() => setLedgerVersion((v) => v + 1)}
              />
            )}

            {activeTab === "admin" && isAdmin && (
              <AdminPanelPage currentAdminId={authUser.id} />
            )}
          </>
        )}
      </main>

      <footer className="bg-white border-t border-[#E2E8F0] px-6 py-2 text-[11px] text-[#64748B] flex items-center justify-between">
        <span>TideProof — Mangrove Restoration Verification &amp; Audit Intelligence</span>
        <span>Pichavaram Coastal Corridor · Team EcoVoxels</span>
      </footer>
    </div>
  );
}

export default App;
