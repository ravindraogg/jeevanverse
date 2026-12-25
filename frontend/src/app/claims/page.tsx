"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  FilePlus2,
  FileText,
  RefreshCw,
  Search,
} from "lucide-react";
import { api, ClaimSummary, ClaimsSummary, formatINR } from "@/lib/api/client";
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

const PAGE_SIZE = 20;

export default function ClaimsQueuePage() {
  const { hasPermission } = useRole();
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [summary, setSummary] = useState<ClaimsSummary | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [riskFilter, setRiskFilter] = useState("");
  const [claimTypeFilter, setClaimTypeFilter] = useState("");
  const [soapFilter, setSoapFilter] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState<string[]>([]);

  const load = useCallback(async () => {
    if (!hasPermission("claims:read")) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrors([]);
    const [listResult, summaryResult] = await Promise.allSettled([
      api.listClaims({
        search: search || undefined,
        status: statusFilter || undefined,
        risk_level: riskFilter || undefined,
        claim_type: claimTypeFilter || undefined,
        soap_status: soapFilter || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        page,
        page_size: PAGE_SIZE,
      }),
      api.getClaimsSummary(),
    ]);
    const nextErrors: string[] = [];
    if (listResult.status === "fulfilled") {
      setClaims(listResult.value.items);
      setTotal(listResult.value.total);
    } else {
      setClaims([]);
      setTotal(0);
      nextErrors.push(listResult.reason instanceof Error ? listResult.reason.message : String(listResult.reason));
    }
    if (summaryResult.status === "fulfilled") {
      setSummary(summaryResult.value);
    } else {
      nextErrors.push(summaryResult.reason instanceof Error ? summaryResult.reason.message : String(summaryResult.reason));
    }
    setErrors(nextErrors);
    setLoading(false);
  }, [
    claimTypeFilter,
    dateFrom,
    dateTo,
    hasPermission,
    page,
    riskFilter,
    search,
    soapFilter,
    statusFilter,
  ]);

  useEffect(() => {
    void load();
  }, [load]);

  const applySearch = () => {
    setPage(1);
    setSearch(searchInput.trim());
  };

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setStatusFilter("");
    setRiskFilter("");
    setClaimTypeFilter("");
    setSoapFilter("");
    setDateFrom("");
    setDateTo("");
    setPage(1);
  };

  if (!hasPermission("claims:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your current role does not have permission to view the claims queue.
      </div>
    );
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const firstRow = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const lastRow = Math.min(total, page * PAGE_SIZE);
  const hasActiveFilters = Boolean(
    search || statusFilter || riskFilter || claimTypeFilter || soapFilter || dateFrom || dateTo
  );

  return (
    <div className="space-y-5 max-w-6xl">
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
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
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

      {loading && !summary ? (
        <KpiSkeletonRow count={5} />
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Tenant Total</div>
            <div className="mt-1 text-2xl font-semibold">{summary?.total_claims ?? 0}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Open Backlog</div>
            <div className="mt-1 text-2xl font-semibold text-sky-600">{summary?.open_count ?? 0}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Needs Review</div>
            <div className="mt-1 text-2xl font-semibold text-amber-600">{summary?.needs_review_count ?? 0}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">High Risk</div>
            <div className="mt-1 text-2xl font-semibold text-red-600">{summary?.high_risk_count ?? 0}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-[11px] font-medium uppercase text-slate-500 dark:text-slate-400">Failed</div>
            <div className="mt-1 text-2xl font-semibold text-red-600">{summary?.failed_count ?? 0}</div>
          </div>
        </div>
      )}

      <div className="bg-white dark:bg-[#111827] p-3 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
        <div className="flex flex-wrap gap-3">
          <div className="relative flex-1 min-w-60">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  applySearch();
                }
              }}
              placeholder="Search claim ID, policy number, or patient name..."
              className="w-full pl-9 pr-3 py-2 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
            />
          </div>
          <button
            type="button"
            onClick={applySearch}
            className="px-4 py-2 text-sm font-medium bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 rounded-xl hover:opacity-90 transition-opacity"
          >
            Search
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            aria-label="Status filter"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
          >
            <option value="">All Statuses</option>
            <option value="queued">Queued</option>
            <option value="processing">Processing</option>
            <option value="needs_review">Needs Review</option>
            <option value="ready">Ready</option>
            <option value="decided">Decided</option>
            <option value="failed">Failed</option>
          </select>
          <select
            aria-label="Risk filter"
            value={riskFilter}
            onChange={(e) => {
              setRiskFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
          >
            <option value="">All Risks</option>
            <option value="low">Low risk</option>
            <option value="medium">Medium risk</option>
            <option value="high">High risk</option>
          </select>
          <select
            aria-label="Claim type filter"
            value={claimTypeFilter}
            onChange={(e) => {
              setClaimTypeFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
          >
            <option value="">All Claim Types</option>
            <option value="inpatient">Inpatient</option>
            <option value="daycare">Daycare</option>
          </select>
          <select
            aria-label="SOAP status filter"
            value={soapFilter}
            onChange={(e) => {
              setSoapFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
          >
            <option value="">All SOAP Statuses</option>
            <option value="not_pushed">Not pushed</option>
            <option value="pending">Pending</option>
            <option value="retry_scheduled">Retry scheduled</option>
            <option value="failed">Failed</option>
            <option value="RECORDED">Recorded</option>
          </select>
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
            From
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setPage(1);
              }}
              className="px-2 py-1.5 text-xs border border-slate-200 dark:border-slate-700 rounded-lg bg-slate-50 dark:bg-[#0B1120]"
            />
          </label>
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
            To
            <input
              type="date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setPage(1);
              }}
              className="px-2 py-1.5 text-xs border border-slate-200 dark:border-slate-700 rounded-lg bg-slate-50 dark:bg-[#0B1120]"
            />
          </label>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={resetFilters}
              className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline px-1"
            >
              Clear filters
            </button>
          )}
        </div>
      </div>

      {errors.length > 0 && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300 space-y-2"
        >
          {errors.map((err) => (
            <div key={err}>{err}</div>
          ))}
          <button type="button" onClick={() => void load()} className="text-xs font-semibold underline">
            Retry
          </button>
        </div>
      )}

      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="px-4 py-2 bg-slate-50 dark:bg-[#0B1120] border-b border-slate-200 dark:border-slate-800 flex flex-wrap justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400">
          <span>
            Showing {firstRow}–{lastRow} of {total} matching claims
          </span>
          <span>Page {page} of {totalPages}</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm text-left">
            <thead className="bg-slate-50 dark:bg-[#0B1120] border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
              <tr>
                <th className="px-4 py-3">Claim</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3">Policy</th>
                <th className="px-4 py-3">Patient</th>
                <th className="px-4 py-3 text-right">Billed</th>
                <th className="px-4 py-3 text-right">Payable</th>
                <th className="px-4 py-3">Decision</th>
                <th className="px-4 py-3">SOAP</th>
                <th className="px-4 py-3">Risk</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Created</th>
                <th className="px-4 py-3 text-right">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {loading ? (
                <TableSkeletonRows rows={6} cols={12} />
              ) : claims.length === 0 ? (
                <tr>
                  <td colSpan={12} className="px-4 py-14 text-center">
                    <div className="flex flex-col items-center gap-3">
                      <div className="w-12 h-12 rounded-2xl bg-slate-100 dark:bg-slate-800 flex items-center justify-center text-slate-400">
                        <FileText className="w-6 h-6" />
                      </div>
                      <div className="space-y-1">
                        <div className="text-sm font-semibold text-slate-900 dark:text-white">
                          {hasActiveFilters ? "No claims match these filters" : "No claims in queue yet"}
                        </div>
                        <p className="text-xs text-slate-500 dark:text-slate-400">
                          {hasActiveFilters
                            ? "Adjust or clear filters to see more claims."
                            : "Onboard hospital bills, discharge summaries, and member IDs to start automated adjudication."}
                        </p>
                      </div>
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
                      <td className="px-4 py-3 text-xs capitalize text-slate-600 dark:text-slate-400">
                        {c.claim_type}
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
                      <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-400">{c.soap_status}</td>
                      <td className="px-4 py-3">
                        {c.risk_level === "high" ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-[11px] font-semibold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                            <AlertTriangle className="w-3 h-3" />
                            High
                          </span>
                        ) : (
                          <span className="text-xs capitalize text-slate-500 dark:text-slate-400">{c.risk_level}</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-0.5 rounded-lg border text-[11px] font-medium ${statusClass}`}>
                          {c.status.replace("_", " ")}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-500 dark:text-slate-400 whitespace-nowrap">
                        {new Date(c.created_at).toLocaleDateString()}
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
        <div className="px-4 py-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3 text-xs">
          <button
            type="button"
            disabled={page <= 1 || loading}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
          >
            Previous
          </button>
          <span className="text-slate-500 dark:text-slate-400">
            {firstRow}–{lastRow} of {total}
          </span>
          <button
            type="button"
            disabled={page >= totalPages || loading}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
