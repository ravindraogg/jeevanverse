"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  api,
  AuditEventItem,
  ClaimSummary,
  formatINR,
  SoapDeliveryItem,
} from "@/lib/api/client";
import { ROLE_LABELS, useRole } from "@/lib/auth/role-context";
import { ClaimGraph3D } from "@/components/visuals/ClaimGraph3D";
import { KpiSkeletonRow, PanelSkeleton } from "@/components/ui/Skeleton";

export default function DashboardPage() {
  const { role } = useRole();
  const [metrics, setMetrics] = useState<{
    total_claims: number;
    by_status: Record<string, number>;
    by_decision: Record<string, number>;
    by_fraud_signal: Record<string, number>;
  } | null>(null);
  const [soap, setSoap] = useState<{ status: string; endpoint: string } | null>(null);
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [deliveries, setDeliveries] = useState<SoapDeliveryItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    setLoading(true);
    const jobs: Promise<unknown>[] = [
      api.getOperationsMetrics().then(setMetrics),
      api.getSoapHealth().then(setSoap),
    ];

    if (role === "officer" || role === "senior_reviewer" || role === "ops_manager") {
      jobs.push(api.listClaims({ page: 1 }).then((r) => setClaims(r.items)));
    }
    if (role === "integration_admin") {
      jobs.push(api.listSoapDeliveries().then(setDeliveries));
    }
    if (role === "auditor" || role === "senior_reviewer" || role === "ops_manager") {
      jobs.push(api.listGlobalAudit().then(setAuditEvents));
    }

    Promise.all(jobs)
      .catch((e) => setError(String(e)))
      .finally(() => setLoading(false));
  }, [role]);

  const handleRetryDelivery = async (id: string) => {
    try {
      await api.retrySoapDelivery(id);
      setDeliveries(await api.listSoapDeliveries());
    } catch (e) {
      setError(String(e));
    }
  };

  const totalClaims = metrics?.total_claims ?? 0;
  const needsReview = metrics?.by_status["needs_review"] ?? 0;
  const decided = (metrics?.by_status["ready"] ?? 0) + (metrics?.by_status["decided"] ?? 0);
  const fraudTotal = Object.values(metrics?.by_fraud_signal ?? {}).reduce((a, b) => a + b, 0);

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
            {role === "ops_manager" && "Operational throughput, decision mix, and queue backlog."}
            {role === "integration_admin" && "SOAP Core v1 connectivity, delivery queue, and retry controls."}
            {role === "auditor" && "Read-only immutable audit trail, overrides, and compliance history."}
          </p>
        </div>

        {(role === "officer" || role === "senior_reviewer" || role === "ops_manager") && (
          <Link
            href="/claims/new"
            className="px-4 py-2 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 transition-opacity"
          >
            + New Claim
          </Link>
        )}
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      )}

      {/* Clean KPI Row */}
      {loading && !metrics ? (
        <KpiSkeletonRow count={4} />
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Total Claims</div>
          <div className="mt-1.5 text-2xl font-semibold text-slate-900 dark:text-white">{totalClaims}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Needs Review</div>
          <div className="mt-1.5 text-2xl font-semibold text-amber-600">{needsReview}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">Ready / Decided</div>
          <div className="mt-1.5 text-2xl font-semibold text-[#0F766E] dark:text-[#14B8A6]">{decided}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-xs font-medium text-slate-500 dark:text-slate-400 uppercase">SOAP Core</div>
          <div className="mt-1.5 text-lg font-semibold">
            {soap ? (
              <span className={soap.status === "Connected" ? "text-[#0F766E] dark:text-[#14B8A6]" : "text-red-600"}>
                {soap.status}
              </span>
            ) : (
              "Checking…"
            )}
          </div>
        </div>
      </div>
      )}

      {/* Interactive Movable Graph Node Flow */}
      <ClaimGraph3D
        totalClaims={totalClaims}
        needsReview={needsReview}
        decided={decided}
        fraudCount={fraudTotal}
        soapStatus={soap?.status ?? "Checking"}
      />

      {/* Role-specific workspace panel */}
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

      {!loading && role === "ops_manager" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold mb-3">Proposed Decision Mix</h2>
            {metrics && Object.keys(metrics.by_decision).length > 0 ? (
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
            <h2 className="text-sm font-semibold mb-3">Fraud & Quality Signals</h2>
            {metrics && Object.keys(metrics.by_fraud_signal).length > 0 ? (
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
        </div>
      )}

      {!loading && role === "integration_admin" && (
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
          <h2 className="text-sm font-semibold">Recent SOAP Core Deliveries</h2>
          {deliveries.length === 0 ? (
            <p className="text-sm text-slate-500 dark:text-slate-400">No SOAP deliveries recorded yet.</p>
          ) : (
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 uppercase">
                <tr>
                  <th className="p-2">Request ID</th>
                  <th className="p-2">Decision</th>
                  <th className="p-2">Status</th>
                  <th className="p-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {deliveries.map((d) => (
                  <tr key={d.id}>
                    <td className="p-2 font-mono">{d.request_id}</td>
                    <td className="p-2 uppercase">{d.decision}</td>
                    <td className="p-2">{d.status}</td>
                    <td className="p-2 text-right">
                      <button
                        onClick={() => handleRetryDelivery(d.id)}
                        className="px-2.5 py-1 rounded-lg bg-[#0F172A] dark:bg-white text-white dark:text-slate-950"
                      >
                        Retry
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {!loading && role === "auditor" && (
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Immutable Audit Events</h2>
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
