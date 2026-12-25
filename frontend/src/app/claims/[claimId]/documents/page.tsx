"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, FileText, RefreshCw } from "lucide-react";
import { api, ClaimDocument, ClaimSummary } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

export default function ClaimDocumentsPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();
  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [docs, setDocs] = useState<ClaimDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    if (!hasPermission("claims:read")) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    Promise.all([api.getClaim(claimId), api.getDocuments(claimId)])
      .then(([c, d]) => {
        setClaim(c);
        setDocs(d);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [claimId, hasPermission]);

  if (!hasPermission("claims:read")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your role cannot view claim documents.
      </div>
    );
  }

  return (
    <div className="max-w-4xl space-y-5">
      <Link href={`/claims/${claimId}`} className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:underline">
        <ArrowLeft className="w-3.5 h-3.5" /> Back to claim workbench
      </Link>
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
          Documents {claim ? `— ${claim.claim_number}` : ""}
        </h1>
        <button type="button" onClick={load} className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 dark:border-slate-700 text-xs">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
        </button>
      </div>
      {error && <div role="alert" className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">{error}</div>}
      <div className="space-y-2">
        {loading && docs.length === 0 && <div className="text-sm text-slate-500">Loading documents…</div>}
        {!loading && docs.length === 0 && <div className="text-sm text-slate-500">No documents attached to this claim.</div>}
        {docs.map((doc) => (
          <div key={doc.id} className="p-4 rounded-2xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 flex items-start justify-between gap-4">
            <div className="flex items-start gap-3 min-w-0">
              <FileText className="w-5 h-5 text-[#0F766E] shrink-0 mt-0.5" />
              <div className="min-w-0">
                <div className="text-sm font-semibold truncate">{doc.filename}</div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {doc.content_type} · {Math.round(doc.size_bytes / 1024)} KB · {doc.pages.length} page(s)
                </div>
                <div className="text-[10px] font-mono text-slate-400 truncate">SHA-256: {doc.sha256}</div>
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {doc.pages.map((p) => (
                    <span key={p.id} className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-[10px] uppercase">
                      p{p.page_number}: {p.classification} ({Math.round(p.classification_confidence * 100)}%)
                    </span>
                  ))}
                </div>
              </div>
            </div>
            <Link href={`/claims/${claimId}`} className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline shrink-0">
              Open viewer
            </Link>
          </div>
        ))}
      </div>
    </div>
  );
}
