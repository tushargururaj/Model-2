import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  KeyRound,
  RefreshCw,
  Settings,
  Shield,
  UserPlus,
  Users,
} from "lucide-react";
import {
  createAdminUser,
  fetchAdminAuditRecords,
  fetchAdminConfigs,
  fetchAdminUsers,
  updateAdminConfigs,
  updateAdminUser,
} from "../api/client";
import type {
  AdminAuditRecordsResponse,
  AppConfigItem,
  AuthUser,
  UserRole,
} from "../types/tideproof";

type AdminTab = "users" | "audit" | "config";

const ROLE_OPTIONS: Array<{ value: UserRole; label: string }> = [
  { value: "community_lead", label: "Community Lead" },
  { value: "field_auditor", label: "Verifier (Field Auditor)" },
  { value: "carbon_buyer", label: "Carbon Buyer (Read-Only)" },
  { value: "admin", label: "Administrator" },
];

export function AdminPanelPage({ currentAdminId }: { currentAdminId: number }) {
  const [activeTab, setActiveTab] = useState<AdminTab>("users");
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [auditRecords, setAuditRecords] = useState<AdminAuditRecordsResponse | null>(null);
  const [configs, setConfigs] = useState<AppConfigItem[]>([]);
  const [configDrafts, setConfigDrafts] = useState<Record<string, string>>({});

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [roleFilter, setRoleFilter] = useState<"ALL" | UserRole>("ALL");

  // Create user state
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newDisplayName, setNewDisplayName] = useState("");
  const [newOrg, setNewOrg] = useState("");
  const [newAuthOrgs, setNewAuthOrgs] = useState("");
  const [newRole, setNewRole] = useState<UserRole>("field_auditor");
  const [creating, setCreating] = useState(false);

  // Edit user org permissions state
  const [editingOrgUserId, setEditingOrgUserId] = useState<number | null>(null);
  const [editingOrgValue, setEditingOrgValue] = useState("");
  const [savingConfig, setSavingConfig] = useState(false);

  const loadAll = async () => {
    try {
      setLoading(true);
      const [uRes, aRes, cRes] = await Promise.all([
        fetchAdminUsers(),
        fetchAdminAuditRecords(),
        fetchAdminConfigs(),
      ]);
      setUsers(uRes.users);
      setAuditRecords(aRes);
      setConfigs(cRes.configs);
      const drafts: Record<string, string> = {};
      for (const item of cRes.configs) {
        drafts[item.key] = item.value;
      }
      setConfigDrafts(drafts);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load admin console");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setCreating(true);
      setError(null);
      setToast(null);
      const res = await createAdminUser({
        username: newUsername,
        email: newEmail,
        password: newPassword,
        display_name: newDisplayName,
        organization: newOrg,
        authorized_organizations: newAuthOrgs || newOrg,
        role: newRole,
      });
      setToast(`Created account '${res.user.username}' with role '${res.user.role}'.`);
      setNewUsername("");
      setNewEmail("");
      setNewPassword("");
      setNewDisplayName("");
      setNewOrg("");
      setNewAuthOrgs("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user");
    } finally {
      setCreating(false);
    }
  };

  const handleRoleChange = async (userId: number, role: UserRole) => {
    try {
      setError(null);
      setToast(null);
      const res = await updateAdminUser(userId, { role });
      setUsers((prev) => prev.map((u) => (u.id === userId ? res.user : u)));
      setToast(`Updated role for ${res.user.username} to ${role}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role");
    }
  };

  const handleToggleActive = async (user: AuthUser) => {
    try {
      setError(null);
      setToast(null);
      const res = await updateAdminUser(user.id, { is_active: !user.is_active });
      setUsers((prev) => prev.map((u) => (u.id === user.id ? res.user : u)));
      setToast(`${res.user.username} is now ${res.user.is_active ? "active" : "deactivated"}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update account status");
    }
  };

  const handleSaveOrgPermissions = async (userId: number) => {
    try {
      setError(null);
      const res = await updateAdminUser(userId, { authorized_organizations: editingOrgValue });
      setUsers((prev) => prev.map((u) => (u.id === userId ? res.user : u)));
      setEditingOrgUserId(null);
      setToast(`Updated authorized organizations for ${res.user.username}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update permissions");
    }
  };

  const handleSaveConfigs = async (e: FormEvent) => {
    e.preventDefault();
    try {
      setSavingConfig(true);
      setError(null);
      const res = await updateAdminConfigs(configDrafts);
      setConfigs(res.configs);
      setToast("Application configuration updated and recorded to SHA-256 audit ledger.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update application config");
    } finally {
      setSavingConfig(false);
    }
  };

  const visibleUsers =
    roleFilter === "ALL" ? users : users.filter((u) => u.role === roleFilter);

  return (
    <div className="max-w-7xl mx-auto px-6 py-6 space-y-6">
      <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-[#0F766E]" />
            <h1 className="text-base font-semibold text-[#0F172A]">
              Administrator Governance Console
            </h1>
          </div>
          <p className="text-xs text-[#64748B] mt-1">
            Manage user &amp; verifier accounts, role assignments, organization access permissions, audit records, and platform configurations.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-[#E2E8F0] bg-white hover:bg-[#F1F5F9] text-xs font-medium text-[#475569] cursor-pointer self-start"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </section>

      <div className="flex flex-wrap gap-2">
        {(
          [
            { id: "users", label: `Users & Roles (${users.length})`, icon: Users },
            { id: "audit", label: "Audit Records", icon: KeyRound },
            { id: "config", label: "Application Config", icon: Settings },
          ] as const
        ).map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-medium border cursor-pointer ${
                activeTab === tab.id
                  ? "bg-[#F0FDFA] border-[#0F766E] text-[#0F766E]"
                  : "bg-white border-[#E2E8F0] text-[#475569] hover:bg-[#F1F5F9]"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {toast && (
        <div className="p-3.5 rounded-md bg-[#ECFDF5] border border-[#A7F3D0] text-xs text-[#065F46] flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {error && (
        <div className="p-3.5 rounded-md bg-[#FFF1F2] border border-[#FECDD3] text-xs text-[#9F1239] flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading && users.length === 0 ? (
        <div className="bg-white border border-[#E2E8F0] rounded-lg p-8 text-sm text-[#64748B]">
          Loading governance data...
        </div>
      ) : (
        <>
          {activeTab === "users" && (
            <div className="space-y-6">
              {/* Create Account Form */}
              <section className="bg-white border border-[#E2E8F0] rounded-lg p-5 space-y-4">
                <div className="flex items-center gap-2">
                  <UserPlus className="w-4 h-4 text-[#0F766E]" />
                  <h2 className="text-sm font-semibold text-[#0F172A]">
                    Provision New Account (Verifier / Community / Admin / Buyer)
                  </h2>
                </div>
                <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  <input
                    type="text"
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value)}
                    placeholder="Username (min 3 chars)"
                    required
                    minLength={3}
                    className="px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                  <input
                    type="email"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    placeholder="Email address"
                    required
                    className="px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Initial password (min 8 chars)"
                    required
                    minLength={8}
                    className="px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                  <input
                    type="text"
                    value={newDisplayName}
                    onChange={(e) => setNewDisplayName(e.target.value)}
                    placeholder="Display Name"
                    required
                    className="px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                  <input
                    type="text"
                    value={newOrg}
                    onChange={(e) => setNewOrg(e.target.value)}
                    placeholder="Primary Organization"
                    required
                    className="px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                  <div className="flex gap-2">
                    <select
                      value={newRole}
                      onChange={(e) => setNewRole(e.target.value as UserRole)}
                      className="flex-1 px-3 py-1.5 rounded-md border border-[#CBD5E1] bg-white text-xs"
                    >
                      {ROLE_OPTIONS.map((r) => (
                        <option key={r.value} value={r.value}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                    <button
                      type="submit"
                      disabled={creating}
                      className="px-4 py-1.5 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                    >
                      {creating ? "Creating..." : "Create"}
                    </button>
                  </div>
                  <input
                    type="text"
                    value={newAuthOrgs}
                    onChange={(e) => setNewAuthOrgs(e.target.value)}
                    placeholder="Authorized Organizations (comma-separated, optional)"
                    className="sm:col-span-2 lg:col-span-3 px-3 py-1.5 rounded-md border border-[#CBD5E1] text-xs"
                  />
                </form>
              </section>

              {/* Users Table */}
              <section className="bg-white border border-[#E2E8F0] rounded-lg overflow-hidden">
                <div className="px-5 py-3.5 border-b border-[#E2E8F0] flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-sm font-semibold text-[#0F172A]">
                    Accounts &amp; Access Permissions
                  </h2>
                  <div className="flex flex-wrap gap-1.5">
                    {(["ALL", "community_lead", "field_auditor", "admin", "carbon_buyer"] as const).map(
                      (r) => (
                        <button
                          key={r}
                          type="button"
                          onClick={() => setRoleFilter(r)}
                          className={`px-2.5 py-1 rounded-full text-[11px] font-medium border cursor-pointer ${
                            roleFilter === r
                              ? "bg-[#F0FDFA] border-[#0F766E] text-[#0F766E]"
                              : "bg-white border-[#E2E8F0] text-[#475569]"
                          }`}
                        >
                          {r === "ALL" ? "All" : r}
                        </button>
                      )
                    )}
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[#64748B]">
                        <th className="py-2.5 px-4 font-medium">User</th>
                        <th className="py-2.5 px-4 font-medium">Organization &amp; Scope</th>
                        <th className="py-2.5 px-4 font-medium">Assigned Role</th>
                        <th className="py-2.5 px-4 font-medium">Status</th>
                        <th className="py-2.5 px-4 font-medium text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0]">
                      {visibleUsers.map((u) => (
                        <tr key={u.id}>
                          <td className="py-3 px-4">
                            <div className="font-semibold text-[#0F172A]">{u.display_name}</div>
                            <div className="font-mono-code text-[11px] text-[#64748B]">
                              {u.username} · {u.email ?? "no-email"}
                            </div>
                          </td>
                          <td className="py-3 px-4">
                            <div className="text-[#0F172A] font-medium">{u.organization}</div>
                            {editingOrgUserId === u.id ? (
                              <div className="flex items-center gap-1.5 mt-1">
                                <input
                                  type="text"
                                  value={editingOrgValue}
                                  onChange={(e) => setEditingOrgValue(e.target.value)}
                                  className="px-2 py-1 rounded border border-[#CBD5E1] text-[11px] w-64"
                                />
                                <button
                                  type="button"
                                  onClick={() => void handleSaveOrgPermissions(u.id)}
                                  className="px-2 py-1 rounded bg-[#0F766E] text-white text-[11px] cursor-pointer"
                                >
                                  Save
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingOrgUserId(null)}
                                  className="px-2 py-1 rounded border border-[#CBD5E1] text-[11px] cursor-pointer"
                                >
                                  Cancel
                                </button>
                              </div>
                            ) : (
                              <div className="text-[11px] text-[#64748B] flex items-center gap-2">
                                <span>
                                  Scope: {(u.authorized_organizations ?? [u.organization]).join(", ")}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setEditingOrgUserId(u.id);
                                    setEditingOrgValue(
                                      (u.authorized_organizations ?? [u.organization]).join(",")
                                    );
                                  }}
                                  className="text-[#0F766E] hover:underline cursor-pointer"
                                >
                                  Edit Scope
                                </button>
                              </div>
                            )}
                          </td>
                          <td className="py-3 px-4">
                            <select
                              value={u.role}
                              disabled={u.id === currentAdminId}
                              onChange={(e) => void handleRoleChange(u.id, e.target.value as UserRole)}
                              className="px-2.5 py-1 rounded border border-[#CBD5E1] bg-white text-xs disabled:opacity-60"
                            >
                              {ROLE_OPTIONS.map((r) => (
                                <option key={r.value} value={r.value}>
                                  {r.label}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td className="py-3 px-4">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${
                                u.is_active
                                  ? "bg-[#ECFDF5] border-[#A7F3D0] text-[#065F46]"
                                  : "bg-[#FFF1F2] border-[#FECDD3] text-[#9F1239]"
                              }`}
                            >
                              {u.is_active ? "Active" : "Deactivated"}
                            </span>
                          </td>
                          <td className="py-3 px-4 text-right">
                            <button
                              type="button"
                              disabled={u.id === currentAdminId}
                              onClick={() => void handleToggleActive(u)}
                              className="px-2.5 py-1 rounded border border-[#CBD5E1] hover:bg-[#F1F5F9] text-xs font-medium text-[#475569] cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed"
                            >
                              {u.is_active ? "Deactivate" : "Reactivate"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}

          {activeTab === "audit" && auditRecords && (
            <div className="space-y-6">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <div className="bg-white border border-[#E2E8F0] rounded-lg p-4">
                  <span className="text-[11px] uppercase text-[#64748B]">Ledger Integrity</span>
                  <p className="text-base font-semibold text-[#0F172A] mt-1">
                    {auditRecords.ledger_valid ? "Verified" : "Broken"} ({auditRecords.total_blocks} blocks)
                  </p>
                </div>
                <div className="bg-white border border-[#E2E8F0] rounded-lg p-4">
                  <span className="text-[11px] uppercase text-[#64748B]">Human Decisions</span>
                  <p className="text-base font-semibold text-[#0F172A] tabular-nums mt-1">
                    {auditRecords.verification_decisions.length}
                  </p>
                </div>
                <div className="bg-white border border-[#E2E8F0] rounded-lg p-4">
                  <span className="text-[11px] uppercase text-[#64748B]">Evidence Requests</span>
                  <p className="text-base font-semibold text-[#0F172A] tabular-nums mt-1">
                    {auditRecords.evidence_requests.length}
                  </p>
                </div>
                <div className="bg-white border border-[#E2E8F0] rounded-lg p-4">
                  <span className="text-[11px] uppercase text-[#64748B]">Scheduled Inspections</span>
                  <p className="text-base font-semibold text-[#0F172A] tabular-nums mt-1">
                    {auditRecords.inspection_schedules.length}
                  </p>
                </div>
              </div>

              <section className="bg-white border border-[#E2E8F0] rounded-lg overflow-hidden">
                <div className="px-5 py-3.5 border-b border-[#E2E8F0]">
                  <h2 className="text-sm font-semibold text-[#0F172A]">
                    Recent Cryptographic Audit Records
                  </h2>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-[#F8FAFC] border-b border-[#E2E8F0] text-[#64748B]">
                        <th className="py-2.5 px-4 font-medium">Block</th>
                        <th className="py-2.5 px-4 font-medium">Target</th>
                        <th className="py-2.5 px-4 font-medium">Action</th>
                        <th className="py-2.5 px-4 font-medium">Actor</th>
                        <th className="py-2.5 px-4 font-medium">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0]">
                      {auditRecords.recent_blocks.map((blk) => (
                        <tr key={blk.block_index}>
                          <td className="py-2.5 px-4 font-mono-code tabular-nums">#{blk.block_index}</td>
                          <td className="py-2.5 px-4 font-mono-code text-[#0F766E]">{blk.claim_id}</td>
                          <td className="py-2.5 px-4 font-medium text-[#0F172A]">{blk.action}</td>
                          <td className="py-2.5 px-4 text-[#475569]">{blk.editor_role}</td>
                          <td className="py-2.5 px-4 text-[#64748B] tabular-nums">{blk.timestamp}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}

          {activeTab === "config" && (
            <section className="bg-white border border-[#E2E8F0] rounded-lg p-6 max-w-3xl space-y-4">
              <div>
                <h2 className="text-sm font-semibold text-[#0F172A]">
                  Platform Configuration
                </h2>
                <p className="text-xs text-[#64748B] mt-0.5">
                  Changes are persisted to SQLite and signed into the SHA-256 audit ledger.
                </p>
              </div>
              <form onSubmit={handleSaveConfigs} className="space-y-4">
                {configs.map((cfg) => (
                  <div
                    key={cfg.key}
                    className="p-3.5 rounded-md bg-[#F8FAFC] border border-[#E2E8F0] grid grid-cols-1 sm:grid-cols-2 gap-3 items-center"
                  >
                    <div>
                      <p className="font-mono-code text-xs font-semibold text-[#0F172A]">{cfg.key}</p>
                      <p className="text-[11px] text-[#64748B] mt-0.5">{cfg.description}</p>
                    </div>
                    <div>
                      <input
                        type="text"
                        value={configDrafts[cfg.key] ?? ""}
                        onChange={(e) =>
                          setConfigDrafts((prev) => ({ ...prev, [cfg.key]: e.target.value }))
                        }
                        className="w-full px-3 py-1.5 rounded-md border border-[#CBD5E1] bg-white text-xs font-mono-code"
                      />
                      {cfg.updated_by && (
                        <p className="text-[10px] text-[#64748B] mt-1">
                          Last updated by {cfg.updated_by} at {cfg.updated_at}
                        </p>
                      )}
                    </div>
                  </div>
                ))}
                <button
                  type="submit"
                  disabled={savingConfig}
                  className="px-4 py-2 rounded-md bg-[#0F766E] hover:bg-[#115E59] text-white text-xs font-medium cursor-pointer disabled:opacity-50"
                >
                  {savingConfig ? "Saving Config..." : "Save Configuration & Sign Audit Block"}
                </button>
              </form>
            </section>
          )}
        </>
      )}
    </div>
  );
}
