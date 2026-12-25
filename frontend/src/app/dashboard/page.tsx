"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  api,
  AuditEventItem,
  ClaimSummary,
  ClaimsSummary,
  formatINR,
  SoapDeliveryItem,
} from "@/lib/api/client";
import { ROLE_LABELS, useRole } from "@/lib/auth/role-context";
import { ClaimGraph3D } from "@/components/visuals/ClaimGraph3D";
import { KpiSkeletonRow, PanelSkeleton } from "@/components/ui/Skeleton";

const TERMINAL_SOAP_STATUSES = new Set([
  "RECORDED",
  "SUBMITTED",
  "ACCEPTED",
  "APPROVED",
  "PARTIAL",
  "REJECTED",
  "QUERY",
  "PROCESSED",
]);

function emptySummary(): ClaimsSummary {
  return {
    total_claims: 0,
    by_status: {},
    by_decision: {},
    by_fraud_signal: {},
    by_risk: {},
    by_soap_status: {},
    by_claim_type: {},
    open_count: 0,
    needs_review_count: 0,
    high_risk_count: 0,
    failed_count: 0,
    decided_count: 0,
    oldest_open_age_hours: 0,
    average_open_age_hours: 0,
  };
}

export default function DashboardPage() {
  const { role, hasPermission } = useRole();
  const [metrics, setMetrics] = useState<ClaimsSummary | null>(null);
  const [soap, setSoap] = useState<{ status: string; endpoint: string } | null>(null);
  const [soapAccess, setSoapAccess] = useState(false);
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [deliveries, setDeliveries] = useState<SoapDeliveryItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [errors, setErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);

  const canViewSoap = role === "integration_admin" || role === "ops_manager" || role === "auditor";

  const load = useCallback(async () => {
    setErrors([]);
    setNotice(null);
    setLoading(true);
    setSoapAccess(canViewSoap);
    const tasks: Promise<void>[] = [];

    if (role === "integration_admin") {
      tasks.push(
        api.getOperationsMetrics().then((m) => {
          setMetrics({
            ...emptySummary(),
            total_claims: m.total_claims,
            by_status: m.by_status,
            by_decision: m.by_decision,
            by_fraud_signal: m.by_fraud_signal,
          });
        })
      );
    } else {
      tasks.push(api.getClaimsSummary().then(setMetrics));
    }

    if (canViewSoap) {
      tasks.push(api.getSoapHealth().then(setSoap));
    } else {
      setSoap(null);
    }

    if (hasPermission("claims:read") && role !== "auditor") {
      tasks.push(api.listClaims({ page: 1, page_size: 20 }).then((r) => setClaims(r.items)));
    }
    if (role === "integration_admin") {
      tasks.push(api.listSoapDeliveries().then(setDeliveries));
    }
    if (role === "auditor" || role === "senior_reviewer" || role === "ops_manager") {
      tasks.push(api.listGlobalAudit(undefined, 20).then(setAuditEvents));
    }

    const results = await Promise.allSettled(tasks);
    const nextErrors = results
      .filter((r): r is PromiseRejectedResult => r.status === "rejected")
      .map((r) => (r.reason instanceof Error ? r.reason.message : String(r.reason)));
    if (nextErrors.length > 0) {
      setErrors(Array.from(new Set(nextErrors)));
    }
    setLoading(false);
  }, [canViewSoap, hasPermission, role]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRetryDelivery = async (id: string) => {
    setRetryingId(id);
    setErrors([]);
    setNotice(null);
    try {
      await api.retrySoapDelivery(id);
      setNotice("SOAP delivery requeued for reconciliation/retry.");
      setDeliveries(await api.listSoapDeliveries());
    } catch (e) {
      setErrors([e instanceof Error ? e.message : String(e)]);
    } finally {
      setRetryingId(null);
    }
  };

  const totalClaims = metrics?.total_claims ?? 0;
  const needsReview = metrics?.by_status["needs_review"] ?? 0;
  const decided = (metrics?.by_status["ready"] ?? 0) + (metrics?.by_status["decided"] ?? 0);
  const fraudTotal = Object.values(metrics?.by_fraud_signal ?? {}).reduce((a, b) => a + b, 0);
  const highRisk = metrics?.by_risk["high"] ?? metrics?.high_risk_count ?? 0;
  const openCount = metrics?.open_count ?? 0;

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            {ROLE_LABELS[role]} Dashboard
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            {role === "officer" && "Active claims queue, pending reviews, and quick upload."}
            {role === "senior_reviewer" && "Escalated high-risk claims, fraud flags, and override oversight."}
            {role === "ops_manager" && "Operational throughput, decision mix, queue backlog, and ageing."}
            {role === "integration_admin" && "SOAP Core v1 connectivity, delivery queue, and retry controls."}
            {role === "auditor" && "Read-only hash-chained audit trail, overrides, and compliance history."}
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            className="px-3 py-2 rounded-xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800"
          >
            Refresh
          </button>
          {hasPermission("claims:create") && (
            <Link
              href="/claims/new"
              className="px-4 py-2 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 transition-opacity"
            >
              + New Claim
            </Link>
          )}
        </div>
      </div>

      {errors.length > 0 && (
        <div
          role="alert"
          className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300 space-y-2"
        >
          <div className="font-semibold">Some dashboard data could not be loaded</div>
          <ul className="list-disc pl-5 text-xs space-y-1">
            {errors.map((err) => (
              <li key={err}>{err}</li>
            ))}
          </ul>
          <button
            type="button"
            onClick={() => void load()}
            className="text-xs font-semibold underline"
          >
            Retry
          </button>
        </div>
      )}

      {notice && (
        <div className="p-3 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs text-[#0F766E] dark:text-[#14B8A6]">
          {notice}
        </div>
      )}

      {loading && !metrics ? (
        <KpiSkeletonRow count={4} />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Total Claims</div>
            <div className="mt-1.5 text-2xl font-semibold text-slate-900 dark:text-white">{totalClaims}</div>
            <div className="mt-1 text-[11px] text-slate-400">Open backlog: {openCount}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Needs Review</div>
            <div className="mt-1.5 text-2xl font-semibold text-amber-600">{needsReview}</div>
            <div className="mt-1 text-[11px] text-slate-400">High risk: {highRisk}</div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Ready / Decided</div>
            <div className="mt-1.5 text-2xl font-semibold text-[#0F766E] dark:text-[#14B8A6]">{decided}</div>
            <div className="mt-1 text-[11px] text-slate-400">
              Oldest open: {Math.round(metrics?.oldest_open_age_hours ?? 0)}h
            </div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
            <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">SOAP Core</div>
            <div className="mt-1.5 text-lg font-semibold">
              {!soapAccess ? (
                <span className="text-slate-500 dark:text-slate-400 text-sm">Role restricted</span>
              ) : soap ? (
                <span className={soap.status === "Connected" ? "text-[#0F766E] dark:text-[#14B8A6]" : "text-red-600"}>
                  {soap.status}
                </span>
              ) : (
                "Unavailable"
              )}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">Signals: {fraudTotal}</div>
          </div>
        </div>
      )}

      <ClaimGraph3D
        totalClaims={totalClaims}
        needsReview={needsReview}
        decided={decided}
        fraudCount={fraudTotal}
        soapStatus={soapAccess ? (soap?.status ?? "Unavailable") : "Restricted"}
      />

      {loading ? (
        <PanelSkeleton lines={5} />
      ) : (role === "officer" || role === "senior_reviewer") && (
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              {role === "senior_reviewer" ? "High-Risk & Escalated Claims" : "Recent Claims Queue"}
            </h2>
            <Link href="/claims" className="text-xs font-medium text-[#0F766E] dark:text-[#14B8A6] hover:underline">
              View all →
            </Link>
          </div>
          {claims.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">No claims in queue yet.</p>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800 text-sm">
              {claims
                .filter((c) => (role === "senior_reviewer" ? c.risk_level === "high" || c.status === "needs_review" : true))
                .slice(0, 6)
                .map((c) => (
                  <div key={c.id} className="py-2.5 flex items-center justify-between gap-4">
                    <div>
                      <Link href={`/claims/${c.id}`} className="font-medium text-[#0F766E] dark:text-[#14B8A6] hover:underline">
                        {c.claim_number}
                      </Link>
                      <span className="ml-2 text-xs text-slate-500 dark:text-slate-400">
                        {c.patient_name ?? "Pending OCR"} · {c.policy_number}
                      </span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-xs">{formatINR(c.payable_amount)}</span>
                      <span className="px-2 py-0.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                        {c.status}
                      </span>
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>
      )}

      {!loading && role === "ops_manager" && metrics && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold mb-3">Queue Backlog &amp; Ageing</h2>
            <div className="space-y-2 text-sm">
              <div className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                <span className="text-slate-600 dark:text-slate-400">Open claims</span>
                <span className="font-semibold">{metrics.open_count}</span>
              </div>
              <div className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                <span className="text-slate-600 dark:text-slate-400">Oldest open claim age</span>
                <span className="font-semibold">{metrics.oldest_open_age_hours.toFixed(1)}h</span>
              </div>
              <div className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                <span className="text-slate-600 dark:text-slate-400">Average open claim age</span>
                <span className="font-semibold">{metrics.average_open_age_hours.toFixed(1)}h</span>
              </div>
              <div className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                <span className="text-slate-600 dark:text-slate-400">Failed claims</span>
                <span className="font-semibold text-red-600">{metrics.failed_count}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-600 dark:text-slate-400">High-risk claims</span>
                <span className="font-semibold text-amber-600">{metrics.by_risk["high"] ?? 0}</span>
              </div>
            </div>
          </div>
          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold mb-3">Proposed Decision Mix</h2>
            {Object.keys(metrics.by_decision).length > 0 ? (
              <div className="space-y-2 text-sm">
                {Object.entries(metrics.by_decision).map(([k, v]) => (
                  <div key={k} className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                    <span className="capitalize text-slate-600 dark:text-slate-400">{k}</span>
                    <span className="font-semibold">{v}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500 dark:text-slate-400">No adjudicated claims yet.</p>
            )}
          </div>
          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold mb-3">Fraud &amp; Quality Signals</h2>
            {Object.keys(metrics.by_fraud_signal).length > 0 ? (
              <div className="space-y-2 text-sm">
                {Object.entries(metrics.by_fraud_signal).map(([k, v]) => (
                  <div key={k} className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                    <span className="text-slate-600 dark:text-slate-400">{k}</span>
                    <span className="font-semibold text-amber-600">{v}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500 dark:text-slate-400">No fraud/quality signals flagged yet.</p>
            )}
          </div>
          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold mb-3">SOAP Delivery Status</h2>
            {Object.keys(metrics.by_soap_status).length > 0 ? (
              <div className="space-y-2 text-sm">
                {Object.entries(metrics.by_soap_status).map(([k, v]) => (
                  <div key={k} className="flex justify-between border-b border-slate-100 dark:border-slate-800 pb-1.5">
                    <span className="text-slate-600 dark:text-slate-400">{k}</span>
                    <span className="font-semibold">{v}</span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-500 dark:text-slate-400">No SOAP delivery records yet.</p>
            )}
          </div>
        </div>
      )}

      {!loading && role === "integration_admin" && (
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent SOAP Core Deliveries</h2>
            <Link href="/settings/integrations" className="text-xs font-medium text-[#0F766E] dark:text-[#14B8A6] hover:underline">
              Open SOAP console →
            </Link>
          </div>
          {deliveries.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">No SOAP deliveries recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 uppercase">
                  <tr>
                    <th className="p-2">Request ID</th>
                    <th className="p-2">Decision</th>
                    <th className="p-2">Status</th>
                    <th className="p-2">Attempts</th>
                    <th className="p-2 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {deliveries.slice(0, 8).map((d) => {
                    const retryable =
                      !TERMINAL_SOAP_STATUSES.has(d.status) &&
                      !d.reference_number &&
                      d.status !== "pending" &&
                      d.status !== "retry_scheduled";
                    return (
                      <tr key={d.id}>
                        <td className="p-2 font-mono">{d.request_id}</td>
                        <td className="p-2 uppercase">{d.decision}</td>
                        <td className="p-2">{d.status}</td>
                        <td className="p-2">{d.attempts}</td>
                        <td className="p-2 text-right">
                          {retryable ? (
                            <button
                              type="button"
                              disabled={retryingId === d.id}
                              onClick={() => void handleRetryDelivery(d.id)}
                              className="px-2.5 py-1 rounded-lg bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 disabled:opacity-50"
                            >
                              {retryingId === d.id ? "Queueing…" : "Retry"}
                            </button>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {!loading && role === "auditor" && (
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Hash-Chained Audit Events</h2>
            <Link href="/audit" className="text-xs font-medium text-[#0F766E] dark:text-[#14B8A6] hover:underline">
              Full Audit Log →
            </Link>
          </div>
          {auditEvents.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">No audit events recorded yet.</p>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
              {auditEvents.slice(0, 8).map((ev) => (
                <div key={ev.id} className="py-2 flex justify-between gap-4">
                  <div>
                    <span className="font-semibold">{ev.event_type}</span>
                    <span className="ml-2 text-slate-500 dark:text-slate-400">
                      by {ev.actor_id} ({ev.actor_role})
                    </span>
                  </div>
                  <span className="text-slate-400">{new Date(ev.created_at).toLocaleString()}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
