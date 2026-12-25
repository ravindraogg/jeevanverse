"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, ClaimsSummary } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

export default function AnalyticsPage() {
  const { hasPermission, role } = useRole();
  const [summary, setSummary] = useState<ClaimsSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canView = hasPermission("metrics:read") || hasPermission("claims:read");

  const load = useCallback(async () => {
    if (!canView) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      if (hasPermission("claims:read")) {
        setSummary(await api.getClaimsSummary());
      } else {
        const m = await api.getOperationsMetrics();
        setSummary({
          total_claims: m.total_claims,
          by_status: m.by_status,
          by_decision: m.by_decision,
          by_fraud_signal: m.by_fraud_signal,
          by_risk: {},
          by_soap_status: {},
          by_claim_type: {},
          open_count: 0,
          needs_review_count: m.by_status["needs_review"] ?? 0,
          high_risk_count: 0,
          failed_count: m.by_status["failed"] ?? 0,
          decided_count: m.by_status["decided"] ?? 0,
          oldest_open_age_hours: 0,
          average_open_age_hours: 0,
        });
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [canView, hasPermission]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!canView) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your role cannot view operational analytics.
      </div>
    );
  }

  return (
    <div className="max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Operations Analytics</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Tenant-scoped queue metrics from live claim records ({role.replace("_", " ")} view).
          </p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => void load()} className="px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs">Refresh</button>
          <Link href="/dashboard" className="px-3 py-2 rounded-xl bg-[#0F766E] text-white text-xs font-semibold">Dashboard</Link>
        </div>
      </div>
      {error && (
        <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
          {error} <button type="button" onClick={() => void load()} className="underline font-semibold">Retry</button>
        </div>
      )}
      {loading && !summary && <div className="text-sm text-slate-500">Loading metrics…</div>}
      {summary && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800"><div className="text-[11px] uppercase text-slate-500">Total claims</div><div className="text-2xl font-semibold">{summary.total_claims}</div></div>
            <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800"><div className="text-[11px] uppercase text-slate-500">Open backlog</div><div className="text-2xl font-semibold text-sky-600">{summary.open_count}</div></div>
            <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800"><div className="text-[11px] uppercase text-slate-500">Oldest open age</div><div className="text-2xl font-semibold">{summary.oldest_open_age_hours.toFixed(1)}h</div></div>
            <div className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800"><div className="text-[11px] uppercase text-slate-500">Avg open age</div><div className="text-2xl font-semibold">{summary.average_open_age_hours.toFixed(1)}h</div></div>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {[
              ["By status", summary.by_status],
              ["By decision", summary.by_decision],
              ["By risk", summary.by_risk],
              ["By SOAP status", summary.by_soap_status],
              ["By claim type", summary.by_claim_type],
              ["Fraud / quality signals", summary.by_fraud_signal],
            ].map(([title, data]) => (
              <div key={String(title)} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 space-y-2">
                <h2 className="text-sm font-semibold">{String(title)}</h2>
                {Object.keys(data as Record<string, number>).length === 0 ? (
                  <div className="text-xs text-slate-500">No data yet.</div>
                ) : (
                  Object.entries(data as Record<string, number>).map(([k, v]) => (
                    <div key={k} className="flex justify-between text-xs border-b border-slate-100 dark:border-slate-800 pb-1">
                      <span className="text-slate-600 dark:text-slate-400">{k}</span><span className="font-semibold">{v}</span>
                    </div>
                  ))
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
