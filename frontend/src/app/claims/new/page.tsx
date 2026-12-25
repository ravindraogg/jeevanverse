"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  FileText,
  Image as ImageIcon,
  ShieldCheck,
  Trash2,
  UploadCloud,
} from "lucide-react";
import { api, formatINR } from "@/lib/api/client";
import { useRole } from "@/lib/auth/role-context";

const GUIDELINES = [
  "Final hospital bill / invoice with itemized line amounts",
  "Discharge summary with admission & discharge dates and diagnosis",
  "Starr Health member ID card for policy verification",
  "Prescriptions and diagnostic lab reports (optional)",
];

const PIPELINE_STEPS = [
  "Uploaded, validated, and SHA-256 hashed in private storage",
  "Queued as a durable processing job with stage tracking and retries",
  "Text/OCR extraction with source page provenance & page classification",
  "Policy lookup, fraud checks, and deterministic Decimal adjudication",
  "Officer workbench ready with citations, evidence highlights & audit trail",
];

export default function NewClaimPage() {
  const router = useRouter();
  const { hasPermission } = useRole();
  const [policyNumber, setPolicyNumber] = useState("");
  const [claimNumber, setClaimNumber] = useState("");
  const [claimType, setClaimType] = useState("inpatient");
  const [patientName, setPatientName] = useState("");
  const [diagnosis, setDiagnosis] = useState("");
  const [admissionDate, setAdmissionDate] = useState("");
  const [dischargeDate, setDischargeDate] = useState("");
  const [totalBilled, setTotalBilled] = useState("");

  const [files, setFiles] = useState<File[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const [tilt, setTilt] = useState({ x: 6, y: -8 });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const addFiles = (incoming: FileList | null) => {
    if (!incoming) return;
    const all = Array.from(incoming);
    const valid = all.filter(
      (f) => /\.(pdf|jpe?g|png)$/i.test(f.name) && f.size <= 20 * 1024 * 1024
    );
    if (valid.length === 0) {
      setError("Only PDF, JPG, JPEG, and PNG files up to 20 MB are supported.");
      return;
    }
    if (valid.length !== all.length) {
      setError("Some files were skipped: unsupported type or larger than 20 MB.");
    } else {
      setError(null);
    }
    setFiles((prev) => {
      const existing = new Set(prev.map((x) => `${x.name}:${x.size}`));
      return [...prev, ...valid.filter((f) => !existing.has(`${f.name}:${f.size}`))];
    });
  };

  const removeFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleMove3D = (e: React.MouseEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width - 0.5;
    const py = (e.clientY - r.top) / r.height - 0.5;
    setTilt({ x: -py * 12, y: px * 16 });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (files.length === 0) {
      setError("Please attach at least one claim document before submitting.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("policy_number", policyNumber.trim());
      fd.append("claim_type", claimType);
      if (claimNumber.trim()) fd.append("claim_number", claimNumber.trim());
      if (patientName.trim()) fd.append("patient_name", patientName.trim());
      if (diagnosis.trim()) fd.append("diagnosis", diagnosis.trim());
      if (admissionDate) fd.append("admission_date", admissionDate);
      if (dischargeDate) fd.append("discharge_date", dischargeDate);
      if (totalBilled.trim()) fd.append("total_billed", totalBilled.trim());
      for (const f of files) fd.append("files", f);
      const created = await api.createClaim(fd);
      router.push(`/claims/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setSubmitting(false);
    }
  };

  const totalSizeMB = (files.reduce((acc, f) => acc + f.size, 0) / (1024 * 1024)).toFixed(2);
  const billedPreview = totalBilled ? Number(totalBilled) : null;

  if (!hasPermission("claims:create")) {
    return (
      <div className="p-6 rounded-2xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 text-sm text-amber-800 dark:text-amber-300">
        Your current role does not have permission to onboard new claims.
      </div>
    );
  }

  return (
    <div className="max-w-6xl space-y-5">
      {/* Header */}
      <div>
        <Link
          href="/claims"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white mb-1"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          Back to Claims Queue
        </Link>
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
          Onboard New Claim
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Enter policy, patient, and hospitalisation details alongside uploaded documents.
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left: Onboarding Form */}
        <form
          onSubmit={handleSubmit}
          className="lg:col-span-7 bg-white dark:bg-[#111827] p-6 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-6"
        >
          {/* Section 1: Policy & Claim */}
          <div className="space-y-3">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                1. Policy & Claim Metadata
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Used to look up coverage, room-rent limits, and waiting periods from SOAP Core.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Policy Number *
                </label>
                <input
                  required
                  value={policyNumber}
                  onChange={(e) => setPolicyNumber(e.target.value)}
                  placeholder="e.g. STH2400074"
                  className="w-full px-3.5 py-2.5 text-sm font-mono bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Claim ID (optional)
                </label>
                <input
                  value={claimNumber}
                  onChange={(e) => setClaimNumber(e.target.value)}
                  placeholder="Auto-generated if blank"
                  className="w-full px-3.5 py-2.5 text-sm font-mono bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              {[
                { val: "inpatient", label: "In-Patient Hospitalisation", sub: "24h+ admission" },
                { val: "daycare", label: "Daycare Procedure", sub: "Listed Annexure II" },
              ].map((opt) => (
                <button
                  key={opt.val}
                  type="button"
                  onClick={() => setClaimType(opt.val)}
                  className={`p-3 rounded-xl border text-left transition-colors ${
                    claimType === opt.val
                      ? "bg-[#F0FDFA] dark:bg-[#0F766E]/15 border-[#0F766E] dark:border-[#14B8A6]"
                      : "bg-slate-50 dark:bg-[#0B1120] border-slate-200 dark:border-slate-700 hover:border-slate-300"
                  }`}
                >
                  <div className="text-xs font-semibold text-slate-900 dark:text-white">{opt.label}</div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">{opt.sub}</div>
                </button>
              ))}
            </div>
          </div>

          {/* Section 2: Patient & Hospitalisation Details */}
          <div className="space-y-3 pt-4 border-t border-slate-200 dark:border-slate-800">
            <div>
              <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
                2. Patient & Hospitalisation Details{" "}
                <span className="text-xs font-normal text-slate-400">(optional)</span>
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Leave blank to auto-extract from uploaded documents, or enter manually to pre-populate the workbench.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Patient Name
                </label>
                <input
                  value={patientName}
                  onChange={(e) => setPatientName(e.target.value)}
                  placeholder="e.g. Geeta Menon"
                  className="w-full px-3.5 py-2.5 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Total Billed Amount (INR)
                </label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={totalBilled}
                  onChange={(e) => setTotalBilled(e.target.value)}
                  placeholder="e.g. 51950"
                  className="w-full px-3.5 py-2.5 text-sm font-mono bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Admission Date
                </label>
                <input
                  type="date"
                  value={admissionDate}
                  onChange={(e) => setAdmissionDate(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                  Discharge Date
                </label>
                <input
                  type="date"
                  value={dischargeDate}
                  onChange={(e) => setDischargeDate(e.target.value)}
                  className="w-full px-3.5 py-2.5 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1.5">
                Primary Diagnosis
              </label>
              <input
                value={diagnosis}
                onChange={(e) => setDiagnosis(e.target.value)}
                placeholder="e.g. Dengue fever, Cataract, Acute appendicitis"
                className="w-full px-3.5 py-2.5 text-sm bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-700 rounded-xl focus:outline-none focus:border-[#0F766E] dark:focus:border-[#14B8A6]"
              />
            </div>
          </div>

          {/* Section 3: Drag & Drop Documents */}
          <div className="space-y-2 pt-4 border-t border-slate-200 dark:border-slate-800">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              3. Upload Claim Documents
            </h2>
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                addFiles(e.dataTransfer.files);
              }}
              className={`flex flex-col items-center justify-center gap-2 p-7 rounded-2xl border-2 border-dashed cursor-pointer transition-colors ${
                dragActive
                  ? "border-[#0F766E] dark:border-[#14B8A6] bg-[#F0FDFA] dark:bg-[#0F766E]/10"
                  : "border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-[#0B1120] hover:border-[#0F766E]"
              }`}
            >
              <input
                type="file"
                multiple
                accept=".pdf,.jpg,.jpeg,.png"
                onChange={(e) => addFiles(e.target.files)}
                className="sr-only"
              />
              <div className="w-10 h-10 rounded-2xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 flex items-center justify-center text-[#0F766E] dark:text-[#14B8A6]">
                <UploadCloud className="w-5 h-5" />
              </div>
              <div className="text-sm font-medium text-slate-900 dark:text-white">
                Drop PDF or image files here, or click to browse
              </div>
              <div className="text-xs text-slate-500 dark:text-slate-400">
                Supports PDF, JPG, PNG · Max 20 MB per file
              </div>
            </label>

            {files.length > 0 && (
              <div className="space-y-2 pt-2">
                <div className="flex justify-between text-xs text-slate-500 dark:text-slate-400">
                  <span>{files.length} file(s) attached</span>
                  <span>Total: {totalSizeMB} MB</span>
                </div>
                <ul className="space-y-1.5 max-h-40 overflow-y-auto">
                  {files.map((f, idx) => {
                    const isPdf = f.name.toLowerCase().endsWith(".pdf");
                    return (
                      <li
                        key={`${f.name}-${f.size}`}
                        className="flex items-center justify-between gap-3 px-3 py-2 rounded-xl bg-slate-50 dark:bg-[#0B1120] border border-slate-200 dark:border-slate-800 text-xs"
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          {isPdf ? (
                            <FileText className="w-4 h-4 text-[#0F766E] dark:text-[#14B8A6] shrink-0" />
                          ) : (
                            <ImageIcon className="w-4 h-4 text-amber-600 shrink-0" />
                          )}
                          <span className="truncate font-medium text-slate-800 dark:text-slate-200">
                            {f.name}
                          </span>
                          <span className="text-slate-400 shrink-0">
                            {Math.round(f.size / 1024)} KB
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => removeFile(idx)}
                          aria-label={`Remove ${f.name}`}
                          className="p-1 rounded-lg text-slate-400 hover:text-red-600 hover:bg-red-50 dark:hover:bg-red-950/40"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-xs text-red-700 dark:text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-3 rounded-xl bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950 text-sm font-semibold hover:opacity-95 disabled:opacity-50 transition-opacity"
          >
            {submitting ? "Uploading & Queuing Claim…" : "Submit Claim for Processing"}
          </button>
        </form>

        {/* Right: 3D Live Claim Packet Preview + Guidelines */}
        <div className="lg:col-span-5 space-y-4">
          <div
            onMouseMove={handleMove3D}
            onMouseLeave={() => setTilt({ x: 6, y: -8 })}
            className="p-2"
            style={{ perspective: "1000px" }}
          >
            <div
              className="rounded-2xl bg-[#0F172A] dark:bg-[#020617] text-white p-5 border border-slate-800 shadow-lg transition-transform duration-200 ease-out space-y-4"
              style={{
                transformStyle: "preserve-3d",
                transform: `rotateX(${tilt.x}deg) rotateY(${tilt.y}deg)`,
              }}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-lg bg-[#14B8A6] flex items-center justify-center text-slate-950">
                    <ShieldCheck className="w-4 h-4" />
                  </div>
                  <div className="text-xs font-semibold">Live Claim Packet</div>
                </div>
                <span className="px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-[10px] font-medium text-[#14B8A6] uppercase">
                  {claimType}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">Policy Number</div>
                  <div className="text-sm font-mono font-semibold">{policyNumber || "—"}</div>
                </div>
                <div className="text-right">
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">Total Billed</div>
                  <div className="text-sm font-mono font-semibold text-[#14B8A6]">
                    {billedPreview !== null && !Number.isNaN(billedPreview)
                      ? formatINR(billedPreview)
                      : "—"}
                  </div>
                </div>
              </div>

              <div className="space-y-1 pt-2 border-t border-slate-800 text-xs">
                <div className="flex justify-between gap-2">
                  <span className="text-slate-400">Patient</span>
                  <span className="font-medium truncate">{patientName || "—"}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-400">Diagnosis</span>
                  <span className="font-medium truncate">{diagnosis || "—"}</span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-400">Stay</span>
                  <span className="font-mono text-[11px]">
                    {admissionDate || "—"} → {dischargeDate || "—"}
                  </span>
                </div>
                <div className="flex justify-between gap-2">
                  <span className="text-slate-400">Documents</span>
                  <span className="font-semibold">
                    {files.length} file{files.length === 1 ? "" : "s"} ({totalSizeMB} MB)
                  </span>
                </div>
              </div>
            </div>
          </div>

          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Recommended Documents
            </h3>
            <ul className="space-y-2 text-xs text-slate-700 dark:text-slate-300">
              {GUIDELINES.map((g) => (
                <li key={g} className="flex items-start gap-2">
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6] shrink-0 mt-0.5" />
                  <span>{g}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="bg-white dark:bg-[#111827] p-5 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              What Happens After Submit
            </h3>
            <ol className="space-y-2 text-xs text-slate-600 dark:text-slate-400">
              {PIPELINE_STEPS.map((s, i) => (
                <li key={s} className="flex items-start gap-2.5">
                  <span className="w-4 h-4 rounded-full bg-slate-100 dark:bg-slate-800 text-[10px] font-semibold flex items-center justify-center shrink-0 text-slate-700 dark:text-slate-200">
                    {i + 1}
                  </span>
                  <span>{s}</span>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </div>
    </div>
  );
}
