import Link from "next/link";

export default function NotFound() {
  return (
    <div className="max-w-lg mx-auto mt-16 bg-white p-6 rounded-2xl border border-slate-200 text-center space-y-3">
      <h1 className="text-lg font-semibold text-slate-900">Page Not Found</h1>
      <p className="text-sm text-slate-500">The requested workbench view does not exist.</p>
      <Link
        href="/dashboard"
        className="inline-block px-4 py-2 rounded-xl bg-[#0F766E] text-white text-sm font-medium hover:bg-[#0D9488]"
      >
        Return to Dashboard
      </Link>
    </div>
  );
}
