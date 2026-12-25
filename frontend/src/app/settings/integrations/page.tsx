"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { api, formatINR, SoapDeliveryItem } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";
import { Skeleton } from "@/components/ui/Skeleton";

const TERMINAL_STATUSES = new Set([
  "RECORDED",
  "SUBMITTED",
  "ACCEPTED",
  "APPROVED",
  "PARTIAL",
  "REJECTED",
  "QUERY",
  "PROCESSED",
]);

function isTerminal(delivery: SoapDeliveryItem): boolean {
  return TERMINAL_STATUSES.has(delivery.status) || Boolean(delivery.reference_number);
}

export default function IntegrationsPage() {
  const { hasPermission } = useRole();
  const canView = hasPermission("soap:read");
  const canRetry = hasPermission("soap:retry");
  const [soap, setSoap] = useState<{
    status: string;
    endpoint: string;
    error?: string;
    last_delivery_status?: string | null;
  } | null>(null);
  const [deliveries, setDeliveries] = useState<SoapDeliveryItem[]>([]);
  const [checkingHealth, setCheckingHealth] = useState(true);
  const [loadingDeliveries, setLoadingDeliveries] = useState(true);
  const [errors, setErrors] = useState<string[]>([]);
  const [notice, setNotice] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("ALL");

  const load = useCallback(async () => {
    if (!canView) {
      setCheckingHealth(false);
      setLoadingDeliveries(false);
      return;
    }
    setErrors([]);
    setNotice(null);
    setCheckingHealth(true);
    setLoadingDeliveries(true);
    const [healthResult, deliveryResult] = await Promise.allSettled([
      api.getSoapHealth(),
      api.listSoapDeliveries(),
    ]);
    const nextErrors: string[] = [];
    if (healthResult.status === "fulfilled") {
      setSoap(healthResult.value);
    } else {
      setSoap({
        status: "Disconnected",
        endpoint: "—",
        error: healthResult.reason instanceof Error ? healthResult.reason.message : String(healthResult.reason),
      });
      nextErrors.push(
        healthResult.reason instanceof Error ? healthResult.reason.message : String(healthResult.reason)
      );
    }
    if (deliveryResult.status === "fulfilled") {
      setDeliveries(deliveryResult.value);
    } else {
      nextErrors.push(
        deliveryResult.reason instanceof Error ? deliveryResult.reason.message : String(deliveryResult.reason)
      );
    }
    setErrors(nextErrors);
    setCheckingHealth(false);
    setLoadingDeliveries(false);
  }, [canView]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleRetry = async (deliveryId: string) => {
    setRetryingId(deliveryId);
    setErrors([]);
    setNotice(null);
    try {
      await api.retrySoapDelivery(deliveryId);
      setNotice("SOAP delivery requeued with the same stable RequestId.");
      setDeliveries(await api.listSoapDeliveries());
    } catch (e) {
      setErrors([e instanceof Error ? e.message : String(e)]);
    } finally {
      setRetryingId(null);
    }
  };

  const statuses = useMemo(
    () => Array.from(new Set(deliveries.map((d) => d.status))).sort(),
    [deliveries]
  );
  const filtered = useMemo(
    () => (statusFilter === "ALL" ? deliveries : deliveries.filter((d) => d.status === statusFilter)),
    [deliveries, statusFilter]
  );
  const counts = useMemo(() => {
    return {
      pending: deliveries.filter((d) => d.status === "pending").length,
      retry: deliveries.filter((d) => d.status === "retry_scheduled").length,
      failed: deliveries.filter((d) => d.status === "failed").length,
      terminal: deliveries.filter(isTerminal).length,
    };
  }, [deliveries]);

  if (!canView) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your current role does not have permission to view SOAP Core integration health.
      </div>
    );
  }

  return (
    <div className="max-w-5xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            SOAP Core Integration
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Connectivity, durable outbox deliveries, reconciliation state, and retry controls for Starr
            Health Core v1.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          disabled={checkingHealth || loadingDeliveries}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 text-sm font-medium hover:opacity-90 disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${checkingHealth || loadingDeliveries ? "animate-spin" : ""}`} />
          Refresh Health &amp; Outbox
        </button>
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

      {notice && (
        <div className="p-3 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs text-[#0F766E] dark:text-[#14B8A6]">
          {notice}
        </div>
      )}

      <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-4 text-sm">
        {checkingHealth && !soap ? (
          <div className="space-y-3">
            <div className="flex justify-between">
              <Skeleton className="h-4 w-20" />
              <Skeleton className="h-4 w-28" />
            </div>
            <div className="flex justify-between">
              <Skeleton className="h-4 w-24" />
              <Skeleton className="h-4 w-56" />
            </div>
            <div className="flex justify-between">
              <Skeleton className="h-4 w-36" />
              <Skeleton className="h-4 w-24" />
            </div>
          </div>
        ) : soap ? (
          <>
            <div className="flex justify-between items-center">
              <span className="text-slate-500 dark:text-slate-400">Status</span>
              <span
                className={`px-2.5 py-0.5 rounded-lg text-xs font-semibold border ${
                  soap.status === "Connected"
                    ? "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40"
                    : soap.status === "Unconfigured"
                      ? "bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800"
                      : "bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800"
                }`}
              >
                {soap.status}
              </span>
            </div>
            <div className="flex justify-between items-center gap-4">
              <span className="text-slate-500 dark:text-slate-400">Endpoint</span>
              <span className="font-mono text-xs text-slate-700 dark:text-slate-300 break-all">
                {soap.endpoint || "(not configured)"}
              </span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-slate-500 dark:text-slate-400">Last Delivery Status</span>
              <span className="text-slate-800 dark:text-slate-200">
                {soap.last_delivery_status ?? "No deliveries yet"}
              </span>
            </div>
            {soap.status === "Unconfigured" && (
              <div className="p-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-xs text-amber-800 dark:text-amber-300">
                SOAP credentials/endpoint are not configured in this environment. Decisions can still
                be queued to the external outbox when requested, but delivery remains pending until
                the integration is configured.
              </div>
            )}
            {soap.error && (
              <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
                {soap.error}
              </div>
            )}
          </>
        ) : (
          <div className="text-sm text-slate-500 dark:text-slate-400">Health status unavailable.</div>
        )}
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] uppercase text-slate-500 dark:text-slate-400">Pending</div>
          <div className="mt-1 text-2xl font-semibold">{counts.pending}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] uppercase text-slate-500 dark:text-slate-400">Retry scheduled</div>
          <div className="mt-1 text-2xl font-semibold text-amber-600">{counts.retry}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] uppercase text-slate-500 dark:text-slate-400">Failed</div>
          <div className="mt-1 text-2xl font-semibold text-red-600">{counts.failed}</div>
        </div>
        <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800">
          <div className="text-[11px] uppercase text-slate-500 dark:text-slate-400">Reconciled / terminal</div>
          <div className="mt-1 text-2xl font-semibold text-[#0F766E] dark:text-[#14B8A6]">{counts.terminal}</div>
        </div>
      </div>

      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
        <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Durable SOAP Outbox</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Stable RequestIds are preserved across retries. Uncertain outcomes are reconciled via
              GetClaimStatus before replay.
            </p>
          </div>
          <select
            aria-label="Filter SOAP deliveries"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
          >
            <option value="ALL">All statuses</option>
            {statuses.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </div>

        {loadingDeliveries && deliveries.length === 0 ? (
          <div className="p-5 space-y-3">
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500 dark:text-slate-400">
            No SOAP deliveries match this filter.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 dark:bg-[#0B1120] text-slate-500 dark:text-slate-400 uppercase">
                <tr>
                  <th className="p-3">Claim / RequestId</th>
                  <th className="p-3">Decision</th>
                  <th className="p-3">Status / Reference</th>
                  <th className="p-3">Attempts / Retry</th>
                  <th className="p-3">Reconciliation</th>
                  <th className="p-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filtered.map((d) => {
                  const terminal = isTerminal(d);
                  const retryable = !terminal && d.status !== "pending" && d.status !== "retry_scheduled";
                  return (
                    <tr key={d.id} className="align-top">
                      <td className="p-3">
                        <Link
                          href={`/claims/${d.claim_id}`}
                          className="font-mono text-[#0F766E] dark:text-[#14B8A6] hover:underline"
                        >
                          {d.claim_id.slice(0, 8)}…
                        </Link>
                        <div className="font-mono text-[10px] text-slate-500 break-all mt-0.5">
                          {d.request_id}
                        </div>
                      </td>
                      <td className="p-3">
                        <div className="uppercase font-semibold">{d.decision}</div>
                        <div className="font-mono text-slate-500 dark:text-slate-400">
                          {formatINR(d.payable_amount)}
                        </div>
                      </td>
                      <td className="p-3">
                        <div className="font-semibold">{d.status}</div>
                        <div className="font-mono text-[10px] text-slate-500">
                          {d.reference_number ?? "no reference yet"}
                        </div>
                        {d.last_error && (
                          <div className="mt-1 text-[10px] text-red-600 dark:text-red-400 max-w-xs break-words">
                            {d.last_error}
                          </div>
                        )}
                      </td>
                      <td className="p-3">
                        <div>
                          Attempts: {d.attempts}
                        </div>
                        <div className="text-slate-500 dark:text-slate-400">
                          {d.next_retry_at
                            ? `Next: ${new Date(d.next_retry_at).toLocaleString()}`
                            : "No retry scheduled"}
                        </div>
                      </td>
                      <td className="p-3">
                        <div>
                          {d.reconciled_at
                            ? `Reconciled: ${new Date(d.reconciled_at).toLocaleString()}`
                            : "Not yet reconciled"}
                        </div>
                        <div className="text-slate-500 dark:text-slate-400">
                          Updated: {new Date(d.updated_at).toLocaleString()}
                        </div>
                      </td>
                      <td className="p-3 text-right">
                        {canRetry && retryable ? (
                          <button
                            type="button"
                            disabled={retryingId === d.id}
                            onClick={() => void handleRetry(d.id)}
                            className="px-2.5 py-1 rounded-lg bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 disabled:opacity-50"
                          >
                            {retryingId === d.id ? "Queueing…" : "Retry"}
                          </button>
                        ) : (
                          <span className="text-slate-400">
                            {terminal ? "Terminal" : d.status === "pending" || d.status === "retry_scheduled" ? "Queued" : "No permission"}
                          </span>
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
    </div>
  );
}
