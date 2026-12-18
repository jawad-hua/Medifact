export default function SiteFooter({ className = "" }: { className?: string }) {
  return (
    <footer className={`border-t border-slate-200 px-4 py-4 text-center text-[11px] text-slate-500 ${className}`}>
      <p>&copy; 2026 MediFact. All rights reserved.</p>
    </footer>
  );
}
