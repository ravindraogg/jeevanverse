"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  FileText,
  Loader2,
  Scale,
  ShieldAlert,
  ZoomIn,
  ZoomOut,
  RotateCcw,
} from "lucide-react";
import {
  api,
  API_BASE,
  AdjudicationResult,
  AuditEventItem,
  ClaimDocument,
  ClaimSummary,
  ExtractedField,
  formatINR,
  FraudSignal,
} from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";
import { PanelSkeleton, Skeleton } from "@/components/ui/Skeleton";

type RightTab = "overview" | "adjudication" | "decision";

export default function ClaimDetailPage({ params }: { params: Promise<{ claimId: string }> }) {
  const { claimId } = use(params);
  const { hasPermission } = useRole();

  const [claim, setClaim] = useState<ClaimSummary | null>(null);
  const [docs, setDocs] = useState<ClaimDocument[]>([]);
  const [fields, setFields] = useState<ExtractedField[]>([]);
  const [fraud, setFraud] = useState<FraudSignal[]>([]);
  const [adj, setAdj] = useState<AdjudicationResult | null>(null);
  const [audit, setAudit] = useState<AuditEventItem[]>([]);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedPage, setSelectedPage] = useState<number>(1);
  const [showOcr, setShowOcr] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [activeTab, setActiveTab] = useState<RightTab>("overview");

  const [decision, setDecision] = useState("approve");
  const [payableOverride, setPayableOverride] = useState("");
  const [reason, setReason] = useState("");
  const [pushToSoap, setPushToSoap] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = async () => {
    try {
      const [c, d, f, fr, ad, au] = await Promise.all([
        api.getClaim(claimId),
        api.getDocuments(claimId),
        api.getFields(claimId),
        api.getFraud(claimId),
        api.getAdjudication(claimId),
        api.getAudit(claimId),
      ]);
      setClaim(c);
      setDocs(d);
      setFields(f);
      setFraud(fr);
      setAdj(ad);
      setAudit(au);
      if (!selectedDocId && d.length > 0) {
        setSelectedDocId(d[0].id);
        setSelectedPage(1);
      }
      if (ad) {
        setDecision(c.final_decision ?? ad.decision);
        setPayableOverride(String(c.payable_amount ?? ad.payable_amount));
      }
    } catch (e) {
      setError(String(e));
    }
  };

  useEffect(() => {
    loadAll();
  }, [claimId]);

  useEffect(() => {
    if (!claim || (claim.status !== "queued" && claim.status !== "processing")) return;
    const t = setInterval(loadAll, 2500);
    return () => clearInterval(t);
  }, [claim?.status]);

  const handleDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) {
      setError("A reason is mandatory for officer decisions and overrides.");
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await api.submitDecision(claimId, {
        decision,
        payable_amount: payableOverride ? Number(payableOverride) : undefined,
        reason,
        push_to_soap: pushToSoap,
      });
      setReason("");
      setNotice("Decision recorded and added to immutable audit trail.");
      await loadAll();
    } catch (err) {
      setError(String(err));
    } finally {
      setSaving(false);
    }
  };

  if (!claim) {
    if (error) {
      return (
        <div className="p-4 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-sm text-red-700 dark:text-red-300">
          {error}
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 flex justify-between gap-4">
          <div className="space-y-2">
            <Skeleton className="h-5 w-44" />
            <Skeleton className="h-3.5 w-72" />
          </div>
          <Skeleton className="h-10 w-32" />
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-3">
            <PanelSkeleton lines={5} />
          </div>
          <div className="lg:col-span-5">
            <div className="bg-white dark:bg-[#111827] p-4 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
              <Skeleton className="h-4 w-48" />
              <Skeleton className="h-96 w-full rounded-xl" />
            </div>
          </div>
          <div className="lg:col-span-4 space-y-4">
            <PanelSkeleton lines={5} />
            <PanelSkeleton lines={4} />
          </div>
        </div>
      </div>
    );
  }

  const activeDoc = docs.find((d) => d.id === selectedDocId) ?? docs[0];
  const totalPages = activeDoc?.pages.length ?? 0;
  const activePageObj = activeDoc?.pages.find((p) => p.page_number === selectedPage);
  const pageImgUrl = activeDoc ? `${API_BASE}/api/documents/${activeDoc.id}/pages/${selectedPage}` : "";
  const isProcessing = claim.status === "queued" || claim.status === "processing";
  const hasOcrAny = docs.some((d) => d.pages.some((p) => (p.raw_ocr_text ?? "").trim().length > 0));
  const stageSteps = [
    { label: "Documents Saved", done: docs.length > 0 },
    { label: "V2 Page Classification", done: docs.some((d) => d.pages.length > 0) },
    { label: "Gemini Vision OCR", done: hasOcrAny },
    { label: "Fraud & Policy Math", done: adj !== null },
  ];
  const completedStages = stageSteps.filter((s) => s.done).length;
  const progressPct = isProcessing ? Math.max(18, Math.round((completedStages / stageSteps.length) * 90)) : 100;

  return (
    <div className="space-y-4 max-w-[1440px]">
      {/* Hero Claim Summary Strip */}
      <div className="bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <Link
              href="/claims"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Claims Queue
            </Link>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-semibold text-slate-900 dark:text-white font-mono">
                {claim.claim_number}
              </h1>
              <span className="px-2.5 py-0.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 capitalize">
                {claim.status.replace("_", " ")}
              </span>
              {claim.proposed_decision && (
                <span className="px-2.5 py-0.5 rounded-lg text-xs font-semibold uppercase bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-[#0F766E] dark:text-[#14B8A6] border border-[#99F6E4] dark:border-[#14B8A6]/40">
                  {claim.final_decision ?? claim.proposed_decision}
                </span>
              )}
              {claim.risk_level === "high" && (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-xs font-semibold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                  <AlertTriangle className="w-3 h-3" />
                  High Risk
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500 dark:text-slate-400">
              <span>
                Patient: <strong className="text-slate-800 dark:text-slate-200">{claim.patient_name ?? "—"}</strong>
              </span>
              <span>
                Policy: <strong className="font-mono text-slate-800 dark:text-slate-200">{claim.policy_number}</strong> ({claim.plan_code ?? "SMART"})
              </span>
              <span className="inline-flex items-center gap-1">
                <Calendar className="w-3.5 h-3.5" />
                {claim.admission_date ?? "—"} → {claim.discharge_date ?? "—"}
              </span>
              <span>Diagnosis: {claim.diagnosis ?? "—"}</span>
            </div>
          </div>

          <div className="flex items-center gap-4">
            <div className="text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">Total Billed</div>
              <div className="text-base font-mono font-medium text-slate-700 dark:text-slate-300">
                {formatINR(claim.total_billed)}
              </div>
            </div>
            <div className="h-9 w-px bg-slate-200 dark:bg-slate-800" />
            <div className="text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                {claim.final_decision ? "Final Payable" : "Proposed Payable"}
              </div>
              <div className="text-2xl font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                {formatINR(claim.payable_amount)}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Live Processing Banner (only while model & OCR pipeline run) */}
      {isProcessing && (
        <div className="bg-white dark:bg-[#111827] rounded-2xl border border-[#99F6E4] dark:border-[#14B8A6]/40 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 flex items-center justify-center text-[#0F766E] dark:text-[#14B8A6]">
                <Loader2 className="w-4 h-4 animate-spin" />
              </div>
              <div>
                <div className="text-sm font-semibold text-slate-900 dark:text-white">
                  Analyzing claim documents…
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  Running V2 EfficientNet-B0 classification, Gemini 2.5 Flash OCR, fraud checks, and policy rules. Auto-refreshing live.
                </div>
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-lg bg-[#F0FDFA] dark:bg-[#0F766E]/20 text-xs font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
              {progressPct}%
            </span>
          </div>

          <div className="h-1.5 w-full rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
            <div
              className="h-full bg-[#0F766E] dark:bg-[#14B8A6] transition-all duration-500"
              style={{ width: `${progressPct}%` }}
            />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-0.5">
            {stageSteps.map((st) => (
              <div
                key={st.label}
                className={`flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-[11px] font-medium ${
                  st.done
                    ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#99F6E4] dark:border-[#14B8A6]/40 text-[#0F766E] dark:text-[#14B8A6]"
                    : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400"
                }`}
              >
                {st.done ? (
                  <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                ) : (
                  <Loader2 className="w-3.5 h-3.5 shrink-0 animate-spin opacity-60" />
                )}
                <span className="truncate">{st.label}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {error && (
        <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/20 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs text-[#0F766E] dark:text-[#14B8A6] flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          {notice}
        </div>
      )}

      {/* Three-Column Modern Workbench */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* Left: Uploaded Documents List */}
        <aside className="lg:col-span-3 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Uploaded Documents ({docs.length})
            </h2>
          </div>

          <div className="space-y-2">
            {docs.map((doc) => {
              const isSelected = activeDoc?.id === doc.id;
              const primaryClass = doc.pages[0]?.classification ?? "other";
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => {
                    setSelectedDocId(doc.id);
                    setSelectedPage(1);
                    setZoom(1);
                  }}
                  className={`w-full text-left p-3 rounded-xl border transition-colors space-y-2 ${
                    isSelected
                      ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#0F766E] dark:border-[#14B8A6]"
                      : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-800 hover:border-slate-300 dark:hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-start gap-2.5">
                    <div className="w-10 h-12 rounded-lg overflow-hidden bg-slate-200 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 shrink-0">
                      <img
                        src={`${API_BASE}/api/documents/${doc.id}/pages/1`}
                        alt={doc.filename}
                        className="w-full h-full object-cover"
                      />
                    </div>
                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                        {doc.filename}
                      </div>
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold uppercase bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-[#0F766E] dark:text-[#14B8A6]">
                          {primaryClass}
                        </span>
                        <span className="text-[10px] text-slate-400">
                          {doc.pages.length}p · {Math.round(doc.size_bytes / 1024)} KB
                        </span>
                      </div>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        </aside>

        {/* Center: Uploaded Document Preview */}
        <section className="lg:col-span-5 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <FileText className="w-4 h-4 text-[#0F766E] dark:text-[#14B8A6] shrink-0" />
              <span className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                {activeDoc?.filename ?? "No document"}
              </span>
              {activePageObj && (
                <span className="px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-[10px] font-medium uppercase text-slate-600 dark:text-slate-300">
                  {activePageObj.classification} · {Math.round(activePageObj.classification_confidence * 100)}%
                </span>
              )}
            </div>

            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.2).toFixed(1)))}
                title="Zoom out"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <ZoomOut className="w-3.5 h-3.5" />
              </button>
              <span className="text-[11px] font-mono w-10 text-center text-slate-500">
                {Math.round(zoom * 100)}%
              </span>
              <button
                type="button"
                onClick={() => setZoom((z) => Math.min(2.2, +(z + 0.2).toFixed(1)))}
                title="Zoom in"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <ZoomIn className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setZoom(1)}
                title="Reset zoom"
                className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              {pageImgUrl && (
                <a
                  href={pageImgUrl}
                  target="_blank"
                  rel="noreferrer"
                  title="Open full image"
                  className="p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-600 dark:text-slate-300"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              )}
            </div>
          </div>

          <div className="bg-slate-100 dark:bg-[#0B1120] p-4 max-h-[560px] overflow-auto flex justify-center">
            {activeDoc && activePageObj ? (
              <img
                src={pageImgUrl}
                alt={`${activeDoc.filename} page ${selectedPage}`}
                style={{ width: `${zoom * 100}%`, maxWidth: "none" }}
                className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white shadow-sm transition-all duration-150"
              />
            ) : (
              <div className="py-20 text-sm text-slate-400">Select a document to preview.</div>
            )}
          </div>

          <div className="px-4 py-2.5 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between text-xs">
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={selectedPage <= 1}
                onClick={() => setSelectedPage((p) => Math.max(1, p - 1))}
                className="p-1 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
              <span className="text-slate-600 dark:text-slate-400">
                Page {selectedPage} / {Math.max(1, totalPages)}
              </span>
              <button
                type="button"
                disabled={selectedPage >= totalPages}
                onClick={() => setSelectedPage((p) => Math.min(totalPages, p + 1))}
                className="p-1 rounded-lg border border-slate-200 dark:border-slate-700 disabled:opacity-40"
              >
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
            <button
              type="button"
              onClick={() => setShowOcr((v) => !v)}
              className="text-xs font-semibold text-[#0F766E] dark:text-[#14B8A6] hover:underline"
            >
              {showOcr ? "Hide OCR Text" : "View OCR Text"}
            </button>
          </div>

          {showOcr && activePageObj && (
            <pre className="p-4 bg-slate-50 dark:bg-[#0B1120] border-t border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300 whitespace-pre-wrap max-h-48 overflow-auto">
              {activePageObj.raw_ocr_text || "(No OCR text extracted)"}
            </pre>
          )}
        </section>

        {/* Right: Tabbed Evidence, Adjudication & Decision Studio */}
        <section className="lg:col-span-4 bg-white dark:bg-[#111827] rounded-2xl border border-slate-200 dark:border-slate-800 overflow-hidden">
          <div className="p-2 border-b border-slate-200 dark:border-slate-800 grid grid-cols-3 gap-1 bg-slate-50 dark:bg-[#0B1120]">
            {[
              { id: "overview" as RightTab, label: "Evidence" },
              { id: "adjudication" as RightTab, label: "Line Math" },
              { id: "decision" as RightTab, label: "Decision" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`py-2 rounded-xl text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors ${
                  activeTab === t.id
                    ? "bg-white dark:bg-[#1E293B] text-[#0F766E] dark:text-[#14B8A6] border border-slate-200 dark:border-slate-700"
                    : "text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isProcessing && (
                  <Loader2 className="w-3 h-3 animate-spin text-[#0F766E] dark:text-[#14B8A6]" />
                )}
                {t.label}
              </button>
            ))}
          </div>

          <div className="p-4 space-y-4 max-h-[600px] overflow-y-auto">
            {activeTab === "overview" && (
              <>
                {isProcessing && fields.length === 0 ? (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                      Extracting fields &amp; checking fraud signals…
                    </div>
                    {Array.from({ length: 5 }).map((_, i) => (
                      <div
                        key={i}
                        className="p-3 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-2"
                      >
                        <div className="flex justify-between">
                          <Skeleton className="h-3 w-24" />
                          <Skeleton className="h-3 w-8" />
                        </div>
                        <Skeleton className="h-4 w-40" />
                        <Skeleton className="h-1 w-full rounded-full" />
                      </div>
                    ))}
                  </div>
                ) : (
                  <>
                    {isProcessing && (
                      <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                        <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                        Enriching evidence from Gemini Vision OCR…
                      </div>
                    )}
                    {fraud.length > 0 && (
                      <div className="rounded-2xl overflow-hidden border border-amber-300 dark:border-amber-700/80 bg-amber-50 dark:bg-amber-950/30">
                        {/* Caution Header Strip */}
                        <div className="px-3.5 py-2.5 bg-amber-500 dark:bg-amber-600 text-slate-950 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wide">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>Caution — Risk Signals Detected</span>
                          </div>
                          <span className="px-2 py-0.5 rounded-md bg-slate-950/15 text-[11px] font-bold">
                            {fraud.length}
                          </span>
                        </div>

                        {/* Signal Cards */}
                        <div className="p-3 space-y-2.5">
                          {fraud.map((s) => {
                            const isHigh = s.severity === "high";
                            return (
                              <div
                                key={s.id}
                                className="p-3 rounded-xl bg-white dark:bg-[#111827] border border-amber-200 dark:border-amber-800/70 space-y-2"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <ShieldAlert
                                      className={`w-4 h-4 shrink-0 ${
                                        isHigh ? "text-red-600 dark:text-red-400" : "text-amber-600"
                                      }`}
                                    />
                                    <span className="text-xs font-bold text-slate-900 dark:text-white uppercase tracking-tight">
                                      {s.signal_type.replace(/_/g, " ")}
                                    </span>
                                  </div>
                                  <span
                                    className={`px-2 py-0.5 rounded-md text-[10px] font-bold uppercase border ${
                                      isHigh
                                        ? "bg-red-50 dark:bg-red-950/50 text-red-700 dark:text-red-300 border-red-200 dark:border-red-800"
                                        : "bg-amber-50 dark:bg-amber-950/50 text-amber-800 dark:text-amber-300 border-amber-200 dark:border-amber-800"
                                    }`}
                                  >
                                    {s.severity} risk
                                  </span>
                                </div>

                                <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed">
                                  {s.explanation}
                                </p>

                                <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-100 dark:border-slate-800 text-[10px] text-slate-500 dark:text-slate-400">
                                  <span className="font-mono">
                                    Method: {s.detection_method}
                                  </span>
                                  <span className="font-semibold text-amber-800 dark:text-amber-300">
                                    Confidence: {Math.round(s.confidence * 100)}%
                                  </span>
                                </div>
                              </div>
                            );
                          })}
                          <p className="text-[11px] text-amber-900/80 dark:text-amber-200/80 px-1">
                            Review evidence carefully before deciding — signals indicate anomalies, not automatic proof of fraud.
                          </p>
                        </div>
                      </div>
                    )}

                <div className="space-y-2.5">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Extracted Fields
                  </h3>
                  <div className="space-y-2">
                    {fields.map((f) => (
                      <div
                        key={f.id}
                        className="p-3 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-1.5"
                      >
                        <div className="flex items-center justify-between text-xs">
                          <span className="text-slate-500 dark:text-slate-400 capitalize">
                            {f.field_name.replace(/_/g, " ")}
                          </span>
                          <span className="text-[10px] font-mono text-slate-400">
                            {Math.round(f.confidence * 100)}%
                          </span>
                        </div>
                        <div className="text-sm font-semibold text-slate-900 dark:text-white">
                          {f.field_value ?? "—"}
                        </div>
                        <div className="h-1 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
                          <div
                            className="h-full bg-[#0F766E] dark:bg-[#14B8A6]"
                            style={{ width: `${Math.min(100, Math.round(f.confidence * 100))}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
                  </>
                )}
              </>
            )}

            {activeTab === "adjudication" && (
              <>
                {isProcessing && !adj ? (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                      <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                      Calculating deterministic Decimal deductions…
                    </div>
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-2.5">
                      <Skeleton className="h-4 w-36" />
                      <Skeleton className="h-3 w-full" />
                      <div className="grid grid-cols-2 gap-2 pt-1">
                        <Skeleton className="h-8 w-full" />
                        <Skeleton className="h-8 w-full" />
                      </div>
                    </div>
                    <div className="border border-slate-200 dark:border-slate-800 rounded-xl p-3 space-y-2.5">
                      {Array.from({ length: 4 }).map((_, i) => (
                        <div key={i} className="flex justify-between gap-2">
                          <Skeleton className="h-3.5 w-32" />
                          <Skeleton className="h-3.5 w-16" />
                        </div>
                      ))}
                    </div>
                  </div>
                ) : adj ? (
                  <div className="space-y-4">
                    <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-800 dark:text-white">
                          <Scale className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
                          Calculation Summary
                        </span>
                        <span className="text-[11px] font-semibold uppercase text-[#0F766E] dark:text-[#14B8A6]">
                          {adj.decision}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 dark:text-slate-400">{adj.reason}</p>
                      <div className="grid grid-cols-2 gap-2 pt-1 text-xs">
                        <div>
                          <div className="text-[10px] text-slate-400">Deductions</div>
                          <div className="font-mono font-semibold text-red-600">
                            − {formatINR(adj.total_deductions)}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-[10px] text-slate-400">Payable</div>
                          <div className="font-mono font-semibold text-[#0F766E] dark:text-[#14B8A6]">
                            {formatINR(adj.payable_amount)}
                          </div>
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {adj.policy_clauses.map((cl) => (
                          <span
                            key={cl}
                            className="px-2 py-0.5 rounded-md bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-[10px] font-mono text-slate-600 dark:text-slate-300"
                          >
                            Clause {cl}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2">
                      <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Line-Item Breakdown
                      </h3>
                      <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
                        <table className="w-full text-[11px]">
                          <thead className="bg-slate-50 dark:bg-[#0B1120] text-slate-500">
                            <tr>
                              <th className="p-2 text-left">Item</th>
                              <th className="p-2 text-right">Billed</th>
                              <th className="p-2 text-right">Payable</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                            {adj.line_results.map((lr) => (
                              <tr key={lr.id}>
                                <td className="p-2">
                                  <div className="font-medium text-slate-800 dark:text-slate-200">
                                    {lr.description}
                                  </div>
                                  {lr.reason_codes.length > 0 && (
                                    <div className="text-[10px] text-amber-700 dark:text-amber-400">
                                      {lr.reason_codes.join(", ")}
                                    </div>
                                  )}
                                </td>
                                <td className="p-2 text-right font-mono text-slate-500">
                                  {formatINR(lr.billed_amount)}
                                </td>
                                <td className="p-2 text-right font-mono font-semibold text-slate-900 dark:text-white">
                                  {formatINR(lr.payable_amount)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-500">No adjudication run recorded yet.</p>
                )}
              </>
            )}

            {activeTab === "decision" && (
              <div className="space-y-4">
                {isProcessing && (
                  <div className="flex items-center gap-2 px-3 py-2 rounded-xl bg-[#F0FDFA] dark:bg-[#0F766E]/15 border border-[#99F6E4] dark:border-[#14B8A6]/40 text-xs font-medium text-[#0F766E] dark:text-[#14B8A6]">
                    <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                    Awaiting final adjudication proposal before signing off…
                  </div>
                )}
                {hasPermission("claims:decide") ? (
                  <form onSubmit={handleDecision} className="space-y-3">
                    <div className="grid grid-cols-2 gap-2.5">
                      <div>
                        <label className="block text-[11px] font-medium text-slate-500 mb-1">
                          Decision
                        </label>
                        <select
                          value={decision}
                          onChange={(e) => setDecision(e.target.value)}
                          className="w-full px-2.5 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
                        >
                          <option value="approve">Approve</option>
                          <option value="partial">Partial</option>
                          <option value="query">Query</option>
                          <option value="reject">Reject</option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-[11px] font-medium text-slate-500 mb-1">
                          Payable INR
                        </label>
                        <input
                          type="number"
                          step="0.01"
                          value={payableOverride}
                          onChange={(e) => setPayableOverride(e.target.value)}
                          className="w-full px-2.5 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120] font-mono"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-[11px] font-medium text-slate-500 mb-1">
                        Mandatory Reason
                      </label>
                      <textarea
                        required
                        rows={3}
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        placeholder="Record justification for approval, query, rejection, or override..."
                        className="w-full px-3 py-2 text-xs border border-slate-200 dark:border-slate-700 rounded-xl bg-slate-50 dark:bg-[#0B1120]"
                      />
                    </div>
                    <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
                      <input
                        type="checkbox"
                        checked={pushToSoap}
                        onChange={(e) => setPushToSoap(e.target.checked)}
                      />
                      Push decision to Starr SOAP Core
                    </label>
                    <button
                      type="submit"
                      disabled={saving}
                      className="w-full py-2.5 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-xs font-semibold hover:opacity-95 disabled:opacity-50"
                    >
                      {saving ? "Recording…" : "Submit Audited Decision"}
                    </button>
                  </form>
                ) : (
                  <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-400">
                    Read-only view: your active role cannot submit or override claim decisions.
                  </div>
                )}

                <div className="space-y-2 pt-2 border-t border-slate-200 dark:border-slate-800">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Audit Timeline ({audit.length})
                  </h3>
                  <div className="space-y-2">
                    {audit.map((ev) => (
                      <div key={ev.id} className="border-l-2 border-[#0F766E] dark:border-[#14B8A6] pl-3 py-0.5 text-xs">
                        <div className="font-semibold text-slate-900 dark:text-white">{ev.event_type}</div>
                        <div className="text-[11px] text-slate-500 dark:text-slate-400">
                          {ev.actor_id} ({ev.actor_role}) · {new Date(ev.created_at).toLocaleString()}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
