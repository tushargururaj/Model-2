import { useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  ShieldCheck,
  Sprout,
  UserPlus,
} from "lucide-react";
import {
  loginUser,
  registerCommunityUser,
  requestPasswordReset,
  resetPassword,
} from "../api/client";
import type { AuthUser } from "../types/tideproof";

interface PortalLandingPageProps {
  onSuccess: (user: AuthUser) => void;
}

type CommunityMode = "login" | "register" | "forgot";

const SHOW_LOCAL_DEMO_HELPERS =
  import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEMO_ACCOUNTS !== "false";

function PasswordInput({
  id,
  label,
  value,
  onChange,
  placeholder,
  autoComplete,
  minLength,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (val: string) => void;
  placeholder?: string;
  autoComplete?: string;
  minLength?: number;
}) {
  const [visible, setVisible] = useState(false);

  return (
    <div>
      <label htmlFor={id} className="block text-xs font-medium text-[#475569] mb-1.5">
        {label}
      </label>
      <div className="relative">
        <input
          id={id}
          type={visible ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          autoComplete={autoComplete}
          minLength={minLength}
          required
          className="w-full px-3 py-2 pr-10 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#0F766E]"
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? `Hide ${label}` : `Show ${label}`}
          className="absolute inset-y-0 right-0 px-3 flex items-center text-[#64748B] hover:text-[#0F172A] cursor-pointer"
        >
          {visible ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>
    </div>
  );
}

export function PortalLandingPage({ onSuccess }: PortalLandingPageProps) {
  // Community / User Portal State
  const [communityMode, setCommunityMode] = useState<CommunityMode>("login");
  const [commIdentifier, setCommIdentifier] = useState("");
  const [commPassword, setCommPassword] = useState("");
  const [commLoading, setCommLoading] = useState(false);
  const [commError, setCommError] = useState<string | null>(null);
  const [commNotice, setCommNotice] = useState<string | null>(null);

  // Community Registration State
  const [regDisplayName, setRegDisplayName] = useState("");
  const [regOrg, setRegOrg] = useState("");
  const [regUsername, setRegUsername] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirmPassword, setRegConfirmPassword] = useState("");

  // Community Forgot Password State
  const [forgotIdentifier, setForgotIdentifier] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [recoveryIssued, setRecoveryIssued] = useState(false);

  // Verifier / Administrator Portal State
  const [verIdentifier, setVerIdentifier] = useState("");
  const [verPassword, setVerPassword] = useState("");
  const [verLoading, setVerLoading] = useState(false);
  const [verError, setVerError] = useState<string | null>(null);

  const handleCommunityLogin = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setCommLoading(true);
      setCommError(null);
      setCommNotice(null);
      const res = await loginUser(commIdentifier, commPassword, "community");
      onSuccess(res.user);
    } catch (err) {
      setCommError(err instanceof Error ? err.message : "Community sign-in failed");
    } finally {
      setCommLoading(false);
    }
  };

  const handleCommunityRegister = async (e: FormEvent) => {
    e.preventDefault();
    if (regPassword !== regConfirmPassword) {
      setCommError("Passwords do not match.");
      return;
    }
    try {
      setCommLoading(true);
      setCommError(null);
      setCommNotice(null);
      const res = await registerCommunityUser({
        display_name: regDisplayName,
        organization: regOrg,
        username: regUsername,
        email: regEmail,
        password: regPassword,
      });
      onSuccess(res.user);
    } catch (err) {
      setCommError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setCommLoading(false);
    }
  };

  const handleRequestReset = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setCommLoading(true);
      setCommError(null);
      setCommNotice(null);
      const res = await requestPasswordReset(forgotIdentifier);
      setRecoveryIssued(true);
      if (res.local_recovery_token) {
        setResetToken(res.local_recovery_token);
        setCommNotice(
          `${res.message} Local development recovery token pre-filled below (valid ${res.expires_in_minutes} minutes).`
        );
      } else {
        setCommNotice(res.message);
      }
    } catch (err) {
      setCommError(err instanceof Error ? err.message : "Unable to initiate password recovery");
    } finally {
      setCommLoading(false);
    }
  };

  const handleCompleteReset = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setCommLoading(true);
      setCommError(null);
      const res = await resetPassword(resetToken, newPassword);
      setCommNotice(res.message);
      setRecoveryIssued(false);
      setResetToken("");
      setNewPassword("");
      setCommunityMode("login");
    } catch (err) {
      setCommError(err instanceof Error ? err.message : "Unable to reset password");
    } finally {
      setCommLoading(false);
    }
  };

  const handleVerifierLogin = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setVerLoading(true);
      setVerError(null);
      const res = await loginUser(verIdentifier, verPassword, "verifier_admin");
      onSuccess(res.user);
    } catch (err) {
      setVerError(err instanceof Error ? err.message : "Verifier sign-in failed");
    } finally {
      setVerLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col justify-between px-4 py-10 sm:px-6">
      <div className="max-w-5xl w-full mx-auto space-y-8">
        {/* Platform Header */}
        <header className="text-center space-y-2">
          <div className="inline-flex items-center gap-2.5 px-3 py-1 rounded-full bg-white border border-[#E2E8F0]">
            <span className="w-2.5 h-2.5 rounded-full bg-[#0F766E]" />
            <span className="text-xs font-medium text-[#475569]">
              Coastal Blue-Carbon Verification Platform
            </span>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight text-[#0F172A]">
            TideProof
          </h1>
          <p className="text-sm text-[#475569]">
            Mangrove Restoration Verification &amp; Audit Intelligence
          </p>
        </header>

        {/* Two Separate Portal Cards */}
        <main className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
          {/* CARD 1: COMMUNITY / USER PORTAL */}
          <section
            aria-labelledby="community-portal-heading"
            className="bg-white border border-[#E2E8F0] rounded-lg p-6 space-y-5"
          >
            <div className="flex items-start justify-between gap-3 pb-4 border-b border-[#E2E8F0]">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <Sprout className="w-4 h-4 text-[#0F766E]" />
                  <h2
                    id="community-portal-heading"
                    className="text-sm font-semibold tracking-wide uppercase text-[#0F172A]"
                  >
                    Community / User Portal
                  </h2>
                </div>
                <p className="text-xs text-[#64748B]">
                  For restoration collectives, panchayats, and community proponents submitting claims and field evidence.
                </p>
              </div>
              <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-[#F0FDFA] border border-[#99F6E4] text-[#0F766E] shrink-0">
                Community Access
              </span>
            </div>

            {/* Community Portal Sub-navigation */}
            <div
              role="tablist"
              aria-label="Community portal authentication modes"
              className="grid grid-cols-3 gap-1.5 p-1 rounded-md bg-[#F8FAFC] border border-[#E2E8F0]"
            >
              <button
                type="button"
                role="tab"
                aria-selected={communityMode === "login"}
                onClick={() => {
                  setCommunityMode("login");
                  setCommError(null);
                  setCommNotice(null);
                }}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors cursor-pointer ${
                  communityMode === "login"
                    ? "bg-[#F0FDFA] text-[#0F766E] border border-[#0F766E]/30"
                    : "text-[#475569] hover:text-[#0F172A]"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={communityMode === "register"}
                onClick={() => {
                  setCommunityMode("register");
                  setCommError(null);
                  setCommNotice(null);
                }}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors cursor-pointer ${
                  communityMode === "register"
                    ? "bg-[#F0FDFA] text-[#0F766E] border border-[#0F766E]/30"
                    : "text-[#475569] hover:text-[#0F172A]"
                }`}
              >
                Register
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={communityMode === "forgot"}
                onClick={() => {
                  setCommunityMode("forgot");
                  setCommError(null);
                  setCommNotice(null);
                }}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors cursor-pointer ${
                  communityMode === "forgot"
                    ? "bg-[#F0FDFA] text-[#0F766E] border border-[#0F766E]/30"
                    : "text-[#475569] hover:text-[#0F172A]"
                }`}
              >
                Forgot Password
              </button>
            </div>

            {commNotice && (
              <div
                role="status"
                className="p-3 rounded-md bg-[#ECFDF5] border border-[#A7F3D0] text-xs text-[#065F46] flex items-start gap-2"
              >
                <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{commNotice}</span>
              </div>
            )}

            {commError && (
              <div
                role="alert"
                className="p-3 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-start gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{commError}</span>
              </div>
            )}

            {communityMode === "login" && (
              <form onSubmit={handleCommunityLogin} className="space-y-4">
                <div>
                  <label
                    htmlFor="comm-username"
                    className="block text-xs font-medium text-[#475569] mb-1.5"
                  >
                    Username or Email
                  </label>
                  <input
                    id="comm-username"
                    type="text"
                    value={commIdentifier}
                    onChange={(e) => setCommIdentifier(e.target.value)}
                    placeholder="e.g. shg_lead or community@org.org"
                    autoComplete="username"
                    required
                    className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#0F766E]"
                  />
                </div>

                <PasswordInput
                  id="comm-password"
                  label="Password"
                  value={commPassword}
                  onChange={setCommPassword}
                  placeholder="Enter your password"
                  autoComplete="current-password"
                />

                <button
                  type="submit"
                  disabled={commLoading}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Lock className="w-4 h-4" />
                  <span>{commLoading ? "Signing In..." : "Sign In to Community Portal"}</span>
                </button>

                {SHOW_LOCAL_DEMO_HELPERS && (
                  <div className="pt-3 border-t border-[#E2E8F0] flex items-center justify-between text-xs">
                    <span className="text-[#64748B]">Local demo account:</span>
                    <button
                      type="button"
                      onClick={() => {
                        setCommIdentifier("shg_lead");
                        setCommPassword("tideproof123");
                        setCommError(null);
                      }}
                      className="text-[#0F766E] hover:text-[#115E59] font-medium hover:underline cursor-pointer"
                    >
                      Fill SHG Community Lead (shg_lead)
                    </button>
                  </div>
                )}
              </form>
            )}

            {communityMode === "register" && (
              <form onSubmit={handleCommunityRegister} className="space-y-3.5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label
                      htmlFor="reg-display-name"
                      className="block text-xs font-medium text-[#475569] mb-1.5"
                    >
                      Full Name
                    </label>
                    <input
                      id="reg-display-name"
                      type="text"
                      value={regDisplayName}
                      onChange={(e) => setRegDisplayName(e.target.value)}
                      placeholder="e.g. Kavitha R."
                      required
                      minLength={2}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="reg-org"
                      className="block text-xs font-medium text-[#475569] mb-1.5"
                    >
                      Community / Organization
                    </label>
                    <input
                      id="reg-org"
                      type="text"
                      value={regOrg}
                      onChange={(e) => setRegOrg(e.target.value)}
                      placeholder="e.g. Killai Mangrove SHG"
                      required
                      minLength={2}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label
                      htmlFor="reg-username"
                      className="block text-xs font-medium text-[#475569] mb-1.5"
                    >
                      Username
                    </label>
                    <input
                      id="reg-username"
                      type="text"
                      value={regUsername}
                      onChange={(e) => setRegUsername(e.target.value)}
                      placeholder="e.g. killai_shg"
                      required
                      minLength={3}
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="reg-email"
                      className="block text-xs font-medium text-[#475569] mb-1.5"
                    >
                      Email Address
                    </label>
                    <input
                      id="reg-email"
                      type="email"
                      value={regEmail}
                      onChange={(e) => setRegEmail(e.target.value)}
                      placeholder="name@organization.org"
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <PasswordInput
                    id="reg-password"
                    label="Password (min 8 chars)"
                    value={regPassword}
                    onChange={setRegPassword}
                    placeholder="Create password"
                    autoComplete="new-password"
                    minLength={8}
                  />
                  <PasswordInput
                    id="reg-confirm-password"
                    label="Confirm Password"
                    value={regConfirmPassword}
                    onChange={setRegConfirmPassword}
                    placeholder="Repeat password"
                    autoComplete="new-password"
                    minLength={8}
                  />
                </div>

                <p className="text-[11px] text-[#64748B]">
                  New registrations receive scoped Community User access for submitting and tracking their own organization&apos;s claims.
                </p>

                <button
                  type="submit"
                  disabled={commLoading}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium transition-colors cursor-pointer disabled:opacity-50"
                >
                  <UserPlus className="w-4 h-4" />
                  <span>{commLoading ? "Creating Account..." : "Register Community Account"}</span>
                </button>
              </form>
            )}

            {communityMode === "forgot" && (
              <div className="space-y-4">
                <form onSubmit={handleRequestReset} className="space-y-3">
                  <div>
                    <label
                      htmlFor="forgot-identifier"
                      className="block text-xs font-medium text-[#475569] mb-1.5"
                    >
                      Account Username or Email
                    </label>
                    <input
                      id="forgot-identifier"
                      type="text"
                      value={forgotIdentifier}
                      onChange={(e) => setForgotIdentifier(e.target.value)}
                      placeholder="Enter your username or registered email"
                      required
                      className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={commLoading}
                    className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-md border border-[#0F766E] text-[#0F766E] hover:bg-[#F0FDFA] text-xs font-medium transition-colors cursor-pointer disabled:opacity-50"
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    <span>{commLoading ? "Issuing Token..." : "Request Recovery Token"}</span>
                  </button>
                </form>

                {recoveryIssued && (
                  <form
                    onSubmit={handleCompleteReset}
                    className="pt-4 border-t border-[#E2E8F0] space-y-3"
                  >
                    <div>
                      <label
                        htmlFor="reset-token"
                        className="block text-xs font-medium text-[#475569] mb-1.5"
                      >
                        Recovery Token
                      </label>
                      <input
                        id="reset-token"
                        type="text"
                        value={resetToken}
                        onChange={(e) => setResetToken(e.target.value)}
                        placeholder="Paste recovery token"
                        required
                        className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white font-mono-code text-xs text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
                      />
                    </div>
                    <PasswordInput
                      id="reset-new-password"
                      label="New Password (min 8 chars)"
                      value={newPassword}
                      onChange={setNewPassword}
                      placeholder="Enter new password"
                      autoComplete="new-password"
                      minLength={8}
                    />
                    <button
                      type="submit"
                      disabled={commLoading}
                      className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium transition-colors cursor-pointer disabled:opacity-50"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>{commLoading ? "Updating Password..." : "Reset Password"}</span>
                    </button>
                  </form>
                )}
              </div>
            )}
          </section>

          {/* CARD 2: VERIFIER / ADMINISTRATOR PORTAL */}
          <section
            aria-labelledby="verifier-portal-heading"
            className="bg-white border border-[#E2E8F0] rounded-lg p-6 space-y-5"
          >
            <div className="flex items-start justify-between gap-3 pb-4 border-b border-[#E2E8F0]">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-[#0F766E]" />
                  <h2
                    id="verifier-portal-heading"
                    className="text-sm font-semibold tracking-wide uppercase text-[#0F172A]"
                  >
                    Verifier / Administrator Portal
                  </h2>
                </div>
                <p className="text-xs text-[#64748B]">
                  For accredited mangrove verifiers, platform administrators, and read-only carbon buyers.
                </p>
              </div>
              <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-[#F8FAFC] border border-[#E2E8F0] text-[#475569] shrink-0">
                Audit &amp; Governance
              </span>
            </div>

            <div className="p-3 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] text-xs text-[#475569] space-y-1">
              <p className="font-medium text-[#0F172A]">Role-Enforced Workspace Capabilities</p>
              <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-[#64748B]">
                <li>
                  <span className="font-medium text-[#475569]">Verifier (Field Auditor):</span> Intelligence Map, counterfactual evidence, inspection planning, official verification decisions, and SHA-256 ledger.
                </li>
                <li>
                  <span className="font-medium text-[#475569]">Administrator:</span> User &amp; verifier provisioning, role assignments, permissions, audit oversight, and configuration.
                </li>
                <li>
                  <span className="font-medium text-[#475569]">Carbon Buyer:</span> Read-only due-diligence dossiers, PDF export, and hash verification.
                </li>
              </ul>
            </div>

            {verError && (
              <div
                role="alert"
                className="p-3 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-start gap-2"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{verError}</span>
              </div>
            )}

            <form onSubmit={handleVerifierLogin} className="space-y-4">
              <div>
                <label
                  htmlFor="ver-username"
                  className="block text-xs font-medium text-[#475569] mb-1.5"
                >
                  Username or Email
                </label>
                <input
                  id="ver-username"
                  type="text"
                  value={verIdentifier}
                  onChange={(e) => setVerIdentifier(e.target.value)}
                  placeholder="e.g. auditor, admin, or buyer"
                  autoComplete="username"
                  required
                  className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] bg-white text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:outline-none focus:border-[#0F766E]"
                />
              </div>

              <PasswordInput
                id="ver-password"
                label="Password"
                value={verPassword}
                onChange={setVerPassword}
                placeholder="Enter verifier or admin password"
                autoComplete="current-password"
              />

              <button
                type="submit"
                disabled={verLoading}
                className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium transition-colors cursor-pointer disabled:opacity-50"
              >
                <Lock className="w-4 h-4" />
                <span>
                  {verLoading ? "Authenticating..." : "Sign In to Verification Workspace"}
                </span>
              </button>
            </form>

            {SHOW_LOCAL_DEMO_HELPERS && (
              <div className="pt-3 border-t border-[#E2E8F0] space-y-2">
                <p className="text-[11px] font-medium text-[#64748B] uppercase tracking-wider">
                  Local Demo Credentials (Dev Only)
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setVerIdentifier("auditor");
                      setVerPassword("tideproof123");
                      setVerError(null);
                    }}
                    className="px-2.5 py-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] hover:border-[#0F766E] hover:bg-[#F0FDFA] text-left transition-colors cursor-pointer"
                  >
                    <span className="block text-xs font-semibold text-[#0F172A]">Field Auditor</span>
                    <span className="block text-[11px] text-[#64748B] font-mono-code">auditor</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setVerIdentifier("admin");
                      setVerPassword("tideproof-admin-2026");
                      setVerError(null);
                    }}
                    className="px-2.5 py-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] hover:border-[#0F766E] hover:bg-[#F0FDFA] text-left transition-colors cursor-pointer"
                  >
                    <span className="block text-xs font-semibold text-[#0F172A]">Administrator</span>
                    <span className="block text-[11px] text-[#64748B] font-mono-code">admin</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setVerIdentifier("buyer");
                      setVerPassword("tideproof123");
                      setVerError(null);
                    }}
                    className="px-2.5 py-2 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] hover:border-[#0F766E] hover:bg-[#F0FDFA] text-left transition-colors cursor-pointer"
                  >
                    <span className="block text-xs font-semibold text-[#0F172A]">Carbon Buyer</span>
                    <span className="block text-[11px] text-[#64748B] font-mono-code">buyer</span>
                  </button>
                </div>
              </div>
            )}
          </section>
        </main>
      </div>

      <footer className="max-w-5xl w-full mx-auto pt-8 text-center text-xs text-[#64748B]">
        TideProof · Mangrove Restoration Verification &amp; Audit Intelligence · Pichavaram Coastal Corridor
      </footer>
    </div>
  );
}
