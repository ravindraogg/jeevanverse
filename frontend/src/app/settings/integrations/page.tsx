"use client";

import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "@/lib/api/client";
import { Skeleton } from "@/components/ui/Skeleton";

export default function IntegrationsPage() {
  const [soap, setSoap] = useState<{
    status: string;
    endpoint: string;
    error?: string;
    last_delivery_status?: string | null;
  } | null>(null);
  const [checking, setChecking] = useState(true);

  const check = () => {
    setChecking(true);
    setSoap(null);
    api
      .getSoapHealth()
      .then(setSoap)
      .catch((e) => setSoap({ status: "Disconnected", endpoint: "-", error: String(e) }))
      .finally(() => setChecking(false));
  };

  useEffect(() => {
    check();
  }, []);

  return (
    <div className="max-w-3xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
            SOAP Core Integration
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Live connectivity and delivery status for Starr Health Core v1.
          </p>
        </div>
        <button
          type="button"
          onClick={check}
          disabled={checking}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-[#0F172A] dark:bg-white text-white dark:text-slate-950 text-sm font-medium hover:opacity-90 disabled:opacity-50"
        >
          <RefreshCw className={`w-4 h-4 ${checking ? "animate-spin" : ""}`} />
          Re-check Health
        </button>
      </div>

      <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-4 text-sm">
        {checking || !soap ? (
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
        ) : (
          <>
            <div className="flex justify-between items-center">
              <span className="text-slate-500 dark:text-slate-400">Status</span>
              <span
                className={`px-2.5 py-0.5 rounded-lg text-xs font-semibold border ${
                  soap.status === "Connected"
                    ? "bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border-[#99F6E4] dark:border-[#14B8A6]/40"
                    : "bg-red-50 dark:bg-red-950/40 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800"
                }`}
              >
                {soap.status}
              </span>
            </div>
            <div className="flex justify-between items-center gap-4">
              <span className="text-slate-500 dark:text-slate-400">Endpoint</span>
              <span className="font-mono text-xs text-slate-700 dark:text-slate-300 break-all">
                {soap.endpoint}
              </span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-slate-500 dark:text-slate-400">Last Delivery Status</span>
              <span className="text-slate-800 dark:text-slate-200">
                {soap.last_delivery_status ?? "No deliveries yet"}
              </span>
            </div>
            {soap.error && (
              <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
                {soap.error}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
