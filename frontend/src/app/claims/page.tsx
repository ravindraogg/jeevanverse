"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  FilePlus2,
  FileText,
  RefreshCw,
  Search,
} from "lucide-react";
import { api, ClaimSummary, formatINR } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";
import { KpiSkeletonRow, TableSkeletonRows } from "@/components/ui/Skeleton";

const STATUS_STYLES: Record<string, string> = {
  queued: "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700",
  processing: "bg-sky-50 dark:bg-sky-950/40 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800",
  needs_review: "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800",
  ready: "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40",
  decided: "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40",
  failed: "bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800",
};

export default function ClaimsQueuePage() {
  const { hasPermission } = useRole();
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setLoading(true);
    setError(null);
    api
      .listClaims({ search: search || undefined, status: statusFilter || undefined })
      .then((res) => setClaims(res.items))
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, [statusFilter]);

  const needsReviewCount = claims.filter((c) => c.status === "needs_review").length;
  const readyCount = claims.filter((c) => c.status === "ready" || c.status === "decided").length;
  const highRiskCount = claims.filter((c) => c.risk_level === "high").length;

  return (
    <div className="space-y-5 max-w-6xl">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">Claims Queue</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Review extracted evidence, policy citations, fraud signals, and adjudication proposals.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          {hasPermission("claims:create") && (
            <Link
              href="/claims/new"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 transition-opacity"
            >
              <FilePlus2 className="w-4 h-4" />
              Onboard Claim
            </Link>
          )}
        </div>
      </div>

      {/* Quick Queue Summary Strip */}
      {loading && claims.length === 0 ? (
        <KpiSkeletonRow count={4} />
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">In View</div>
          <div className="mt-1 text-2xl font-semibold">{claims.length}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Needs Review</div>
          <div className="mt-1 text-2xl font-semibold text-amber-600">{needsReviewCount}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Ready / Decided</div>
          <div className="mt-1 text-2xl font-semibold text-[#0F766E] dark:text-[#14B8A6]">{readyCount}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">High Risk</div>
          <div className="mt-1 text-2xl font-semibold text-red-600">{highRiskCount}</div>
        </div>
      </div>
      )}

      {/* Search & Filter Bar */}
      <div className="flex flex-wrap gap-3 bg-white dark:bg-[#111827] p-3 rounded-2xl border border-slate-200 dark:border-slate-800">
        <div className="relative flex-1 min-w-60">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Search claim ID, policy number, or patient name..."
            className="w-full pl-9 pr-3 py-2 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3 py-2 text-sm border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
        >
          <option value="">All Statuses</option>
          <option value="queued">Queued</option>
          <option value="processing">Processing</option>
          <option value="needs_review">Needs Review</option>
          <option value="ready">Ready</option>
          <option value="decided">Decided</option>
          <option value="failed">Failed</option>
        </select>
        <button
          type="button"
          onClick={load}
          className="px-4 py-2 text-sm font-medium bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 rounded-xl hover:opacity-90 transition-opacity"
        >
          Apply
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Queue Table */}
      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 dark:bg-[#0B1120] border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Policy</th>
                <th className="px-4 py-3">Patient</th>
                <th className="px-4 py-3 text-right">Billed</th>
                <th className="px-4 py-3 text-right">Payable</th>
                <th className="px-4 py-3">Decision</th>
                <th className="px-4 py-3">Risk</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {loading ? (
                <TableSkeletonRows rows={6} cols={9} />
              ) : claims.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-14 text-center">
                    <div className="flex flex-col items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-slate-400">
                        <FileText className="w-6 h-6" />
                      </div>
                      <div className="space-y-1">
                        <div className="text-sm font-semibold text-slate-900 dark:text-white">
                          No claims in queue yet
                        </div>
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          Onboard hospital bills, discharge summaries, and member IDs to start automated adjudication.
                        </p>
                      </div>
                      {hasPermission("claims:create") && (
                        <Link
                          href="/claims/new"
                          className="mt-1 inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-xs font-semibold hover:opacity-95"
                        >
                          <FilePlus2 className="w-3.5 h-3.5" />
                          Onboard Your First Claim
                        </Link>
                      )}
                    </div>
                  </td>
                </tr>
              ) : (
                claims.map((c) => {
                  const statusClass = STATUS_STYLES[c.status] ?? STATUS_STYLES.queued;
                  return (
                    <tr key={c.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors">
                      <td className="px-4 py-3 font-semibold text-slate-900 dark:text-white">
                        {c.claim_number}
                      </td>
                      <td className="px-4 py-3 text-slate-600 dark:text-slate-400 font-mono text-xs">
                        {c.policy_number}
                      </td>
                      <td className="px-4 py-3">{c.patient_name ?? "Pending OCR"}</td>
                      <td className="px-4 py-3 text-right font-mono text-xs">{formatINR(c.total_billed)}</td>
                      <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                        {formatINR(c.payable_amount)}
                      </td>
                      <td className="px-4 py-3 uppercase text-[11px] font-semibold text-slate-700 dark:text-slate-300">
                        {c.final_decision ?? c.proposed_decision ?? "—"}
                      </td>
                      <td className="px-4 py-3">
                        {c.risk_level === "high" ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <AlertTriangle className="w-3 h-3" />
                            High
                          </span>
                        ) : (
                          <span className="text-xs text-slate-500 dark:text-slate-400">Low</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded-lg border text-[11px] font-medium ${statusClass}`}>
                          {c.status.replace("_", " ")}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          href={`/claims/${c.id}`}
                          className="inline-flex items-center gap-1 text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
                        >
                          Open
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
