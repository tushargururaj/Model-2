import { useState, type FormEvent } from "react";
import { Lock, ShieldCheck, UserCheck } from "lucide-react";
import { loginUser } from "../api/client";
import type { AuthUser, UserRole } from "../types/tideproof";

interface LoginModalProps {
  onSuccess: (user: AuthUser) => void;
}

export const DEMO_PERSONAS: Array<{
  username: string;
  password: string;
  role: UserRole;
  label: string;
  person: string;
  scope: string;
}> = [
  {
    username: "shg_lead",
    password: "tideproof123",
    role: "community_lead",
    label: "Community Lead",
    person: "Meera K. · Pichavaram Women's SHG",
    scope: "Submit village photo & notebook evidence",
  },
  {
    username: "auditor",
    password: "tideproof123",
    role: "field_auditor",
    label: "Field Auditor",
    person: "R. Nair · Independent Mangrove Auditor",
    scope: "Sign off reconciliation, log inspections & audit ledger",
  },
  {
    username: "buyer",
    password: "tideproof123",
    role: "carbon_buyer",
    label: "Carbon Buyer",
    person: "A. Sharma · BlueCarbon Due-Diligence",
    scope: "Read-only due-diligence, PDF export & hash verification",
  },
];

export function LoginModal({ onSuccess }: LoginModalProps) {
  const [username, setUsername] = useState("auditor");
  const [password, setPassword] = useState("tideproof123");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const performLogin = async (u: string, p: string) => {
    try {
      setLoading(true);
      setError(null);
      const res = await loginUser(u, p);
      onSuccess(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void performLogin(username, password);
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md bg-white border border-[#E2E8F0] rounded-lg p-6 space-y-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="w-2.5 h-2.5 rounded-full bg-[#0F766E]" />
              <span className="text-lg font-semibold tracking-tight text-[#0F172A]">
                TideProof
              </span>
            </div>
            <p className="text-xs text-[#64748B] mt-1">
              Mangrove Restoration Verification &amp; Audit Intelligence
            </p>
          </div>
          <span className="px-2 py-0.5 rounded text-[10px] font-medium bg-[#F8FAFC] border border-[#E2E8F0] text-[#475569]">
            Synthetic Demo Accounts — Offline Auth
          </span>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label htmlFor="login-username" className="block text-xs font-medium text-[#475569] mb-1">
              Username
            </label>
            <input
              id="login-username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
              required
            />
          </div>
          <div>
            <label htmlFor="login-password" className="block text-xs font-medium text-[#475569] mb-1">
              Password
            </label>
            <input
              id="login-password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3 py-2 rounded-md border border-[#CBD5E1] text-sm text-[#0F172A] focus:outline-none focus:border-[#0F766E]"
              required
            />
          </div>

          {error && (
            <div className="p-2.5 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239]">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-sm font-medium transition-colors cursor-pointer disabled:opacity-50"
          >
            <Lock className="w-3.5 h-3.5" />
            <span>{loading ? "Signing In..." : "Sign In"}</span>
          </button>
        </form>

        <div className="pt-4 border-t border-[#E2E8F0] space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-semibold text-[#64748B] uppercase tracking-wider">
              Quick Sign-In Personas
            </span>
            <button
              type="button"
              onClick={() => void performLogin("buyer", "tideproof123")}
              className="text-xs font-medium text-[#0F766E] hover:underline cursor-pointer"
            >
              Continue as Read-Only Buyer
            </button>
          </div>

          <div className="space-y-2">
            {DEMO_PERSONAS.map((p) => (
              <button
                key={p.username}
                type="button"
                disabled={loading}
                onClick={() => {
                  setUsername(p.username);
                  setPassword(p.password);
                  void performLogin(p.username, p.password);
                }}
                className="w-full text-left p-3 rounded-md border border-[#E2E8F0] hover:border-[#0F766E] hover:bg-[#F0FDFA]/50 transition-colors cursor-pointer flex items-start justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <UserCheck className="w-3.5 h-3.5 text-[#0F766E] shrink-0" />
                    <span className="text-xs font-semibold text-[#0F172A]">{p.label}</span>
                  </div>
                  <p className="text-[11px] text-[#475569] mt-0.5 truncate">{p.person}</p>
                  <p className="text-[11px] text-[#64748B] mt-0.5">{p.scope}</p>
                </div>
                <ShieldCheck className="w-4 h-4 text-[#CBD5E1] shrink-0 mt-0.5" />
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
