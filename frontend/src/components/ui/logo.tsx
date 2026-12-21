export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <span
      className={`relative inline-flex items-center justify-center overflow-hidden rounded-lg text-white shadow-[0_0_0_1px_rgb(255_255_255/0.08),0_6px_18px_-6px_rgb(var(--glow-a)/0.7)] ${className}`}
      style={{ background: "linear-gradient(135deg, #7c5cff 0%, #4f7bff 55%, #14b8a6 120%)" }}
    >
      <span aria-hidden className="absolute inset-0 bg-[radial-gradient(80%_60%_at_30%_15%,rgba(255,255,255,0.35),transparent_60%)]" />
      <svg viewBox="0 0 24 24" className="relative h-[58%] w-[58%]" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden>
        <path d="M5 19V5l14 14V5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </span>
  );
}

export function Logo({ subtitle = false }: { subtitle?: boolean }) {
  return (
    <span className="flex items-center gap-2.5">
      <LogoMark />
      <span className="leading-tight">
        <span className="block whitespace-nowrap text-[15px] font-semibold tracking-tight">
          NEXUS <span className="text-muted-foreground">AI</span>
        </span>
        {subtitle && <span className="block font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">Business intelligence</span>}
      </span>
    </span>
  );
}
