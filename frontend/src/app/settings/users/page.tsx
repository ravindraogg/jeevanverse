"use client";

import { ROLE_DEFAULT_ROUTE, ROLE_LABELS, useRole } from "@/lib/auth/role-context";

export default function UsersSettingsPage() {
  const { role, actor } = useRole();
  if (role !== "integration_admin") {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        User provisioning settings are restricted to Integration Admin accounts.
      </div>
    );
  }
  return (
    <div className="max-w-3xl space-y-5">
      <div>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Users &amp; Access</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Authentication and role claims are server-derived. No self-service user administration endpoint is exposed in this release.
        </p>
      </div>
      <div className="p-5 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-3 text-sm">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">Current account</div>
          <div className="mt-1 font-semibold">{actor?.username ?? "—"}</div>
          <div className="text-xs text-slate-500">{role ? ROLE_LABELS[role] : "—"} · tenant {actor?.tenant_id ?? "—"}</div>
        </div>
        <div className="text-xs text-slate-600 dark:text-slate-400 space-y-1.5 pt-2 border-t border-slate-200 dark:border-slate-800">
          <p>Bootstrap accounts are created only when <code className="font-mono">BOOTSTRAP_USER_PASSWORD</code> is configured in the deployment environment; passwords are stored as PBKDF2-SHA256 hashes.</p>
          <p>To change roles or credentials, rotate environment secrets and reseed through the deployment operator. Sessions are signed, expiring bearer tokens and secure cookies.</p>
          <p>Role landing routes: {Object.entries(ROLE_DEFAULT_ROUTE).map(([r, route]) => `${ROLE_LABELS[r as keyof typeof ROLE_LABELS]} → ${route}`).join("; ")}.</p>
        </div>
      </div>
    </div>
  );
}
