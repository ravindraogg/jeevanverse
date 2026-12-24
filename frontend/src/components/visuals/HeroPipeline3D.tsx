"use client";

import { useState } from "react";
import { FileCheck2, ShieldAlert, Scale, Server, ScanText } from "lucide-react";

const LAYERS = [
  {
    id: "ocr",
    title: "OCR & Page Classifier",
    subtitle: "Bill · Discharge · Prescription · ID",
    metric: "5 classes",
    icon: ScanText,
    z: 60,
    offset: "top-6 left-6",
    accent: "bg-[#0F766E] dark:bg-[#14B8A6] text-white dark:text-slate-950",
  },
  {
    id: "fraud",
    title: "Fraud & Quality Signals",
    subtitle: "Duplicates · Dates · Totals · Identity",
    metric: "4 checks",
    icon: ShieldAlert,
    z: 40,
    offset: "top-28 right-4",
    accent: "bg-amber-600 text-white",
  },
  {
    id: "rules",
    title: "Deterministic Rules Engine",
    subtitle: "Decimal Room Cap · Co-pay · Sub-limits",
    metric: "100% traceable",
    icon: Scale,
    z: 20,
    offset: "bottom-20 left-8",
    accent: "bg-[#0F172A] dark:bg-slate-200 text-white dark:text-slate-950",
  },
  {
    id: "soap",
    title: "SOAP Core Adapter",
    subtitle: "Session Refresh · Idempotent Delivery",
    metric: "Core v1",
    icon: Server,
    z: 0,
    offset: "bottom-4 right-10",
    accent: "bg-slate-700 text-white",
  },
];

export function HeroPipeline3D() {
  const [rot, setRot] = useState({ x: 8, y: -12 });

  const handleMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width - 0.5;
    const py = (e.clientY - rect.top) / rect.height - 0.5;
    setRot({ x: -py * 16, y: px * 20 });
  };

  const resetRot = () => setRot({ x: 8, y: -12 });

  return (
    <div
      onMouseMove={handleMove}
      onMouseLeave={resetRot}
      className="relative h-[420px] w-full flex items-center justify-center select-none"
      style={{ perspective: "1200px" }}
    >
      <div
        className="relative w-full max-w-[440px] h-[360px] transition-transform duration-200 ease-out"
        style={{
          transformStyle: "preserve-3d",
          transform: `rotateX(${rot.x}deg) rotateY(${rot.y}deg)`,
        }}
      >
        {/* Solid 3D Base Plane */}
        <div
          className="absolute inset-0 rounded-3xl bg-white dark:bg-[#111827] border border-slate-200 dark:border-slate-800 shadow-lg"
          style={{ transform: "translateZ(-24px)" }}
        >
          <div className="absolute top-4 right-5 flex items-center gap-1.5 text-[11px] font-medium text-slate-400">
            <FileCheck2 className="w-3.5 h-3.5 text-[#0F766E] dark:text-[#14B8A6]" />
            Interactive 3D Stack
          </div>
          <svg
            className="w-full h-full opacity-60"
            viewBox="0 0 440 360"
            fill="none"
            aria-hidden="true"
          >
            <path
              d="M110 85 L290 155 L140 245 L300 305"
              stroke="currentColor"
              strokeWidth="2"
              className="text-[#0F766E] dark:text-[#14B8A6] graph-edge-animated"
            />
            <circle cx="110" cy="85" r="5" className="fill-[#0F766E] dark:fill-[#14B8A6]" />
            <circle cx="290" cy="155" r="5" className="fill-amber-600" />
            <circle cx="140" cy="245" r="5" className="fill-slate-900 dark:fill-slate-200" />
            <circle cx="300" cy="305" r="5" className="fill-slate-600" />
          </svg>
        </div>

        {/* Floating 3D Cards */}
        {LAYERS.map((layer) => {
          const Icon = layer.icon;
          return (
            <div
              key={layer.id}
              className={`absolute ${layer.offset} w-64 p-4 rounded-2xl bg-white dark:bg-[#1E293B] border border-slate-200 dark:border-slate-700 shadow-md transition-transform duration-300 hover:scale-[1.03]`}
              style={{ transform: `translateZ(${layer.z}px)` }}
            >
              <div className="flex items-start justify-between gap-2">
                <div className={`w-8 h-8 rounded-xl flex items-center justify-center ${layer.accent}`}>
                  <Icon className="w-4 h-4" />
                </div>
                <span className="px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-[10px] font-semibold text-slate-600 dark:text-slate-300">
                  {layer.metric}
                </span>
              </div>
              <div className="mt-2.5 text-sm font-semibold text-slate-900 dark:text-white">
                {layer.title}
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                {layer.subtitle}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
