import React from "react";
import { MessageCircle, Sparkles } from "lucide-react";

export interface AuthHighlight {
  icon: React.ReactNode;
  title: string;
  description: string;
}

export interface AuthLayoutProps {
  badgeText: string;
  headline: string;
  subheadline: string;
  highlights: AuthHighlight[];
  footerRightText?: string;
  children: React.ReactNode;
}

export function AuthLayout({
  badgeText,
  headline,
  subheadline,
  highlights,
  footerRightText = "PostgreSQL · FastAPI · Secure",
  children,
}: AuthLayoutProps) {
  return (
    <main className="relative min-h-screen overflow-x-hidden bg-[#070d1a] text-slate-100">
      {/* Shared ambient dark-navy & soft-blue radial glow */}
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_15%_15%,rgba(56,189,248,0.12),transparent_40%),radial-gradient(circle_at_85%_80%,rgba(59,130,246,0.12),transparent_42%)]"
      />

      <div className="relative mx-auto flex min-h-screen max-w-6xl items-center justify-center px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid w-full overflow-hidden rounded-3xl border border-slate-800/90 bg-[#0b1324]/95 shadow-[0_24px_80px_rgba(2,6,23,0.75)] backdrop-blur-xl transition-all duration-300 lg:grid-cols-12">
          {/* Shared Left Brand Panel */}
          <aside className="relative flex flex-col justify-between bg-gradient-to-br from-[#0c1a36] via-[#0e2247] to-[#0a152b] p-8 text-slate-100 lg:col-span-5 lg:p-10">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 opacity-20 [background-image:radial-gradient(rgba(148,163,184,0.45)_1px,transparent_1px)] [background-size:20px_20px]"
            />

            <div className="relative z-10">
              <div className="inline-flex items-center gap-3">
                <span className="grid h-10 w-10 place-items-center rounded-xl border border-sky-400/30 bg-sky-500/15 text-sky-300 shadow-inner shadow-sky-400/10">
                  <MessageCircle size={20} className="fill-sky-400/20" />
                </span>
                <div>
                  <span className="block text-base font-bold tracking-tight text-white">
                    LAN Messenger
                  </span>
                  <span className="block text-[11px] font-medium tracking-wider text-sky-300/80 uppercase">
                    Secure Messaging
                  </span>
                </div>
              </div>

              <div className="mt-10 space-y-4">
                <div className="inline-flex items-center gap-2 rounded-full border border-sky-400/25 bg-sky-400/10 px-3 py-1 text-[11px] font-semibold tracking-wider text-sky-300 uppercase">
                  <Sparkles size={12} />
                  {badgeText}
                </div>

                <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
                  {headline}
                </h1>
                <p className="text-sm leading-relaxed text-slate-300/85">
                  {subheadline}
                </p>
              </div>

              <div className="mt-8 space-y-3.5 border-t border-slate-700/50 pt-7 text-xs text-slate-300">
                {highlights.map((item) => (
                  <div key={item.title} className="flex items-start gap-3">
                    <span className="mt-0.5 shrink-0 text-sky-400">{item.icon}</span>
                    <div>
                      <p className="font-semibold text-slate-100">{item.title}</p>
                      <p className="text-slate-400">{item.description}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <footer className="relative z-10 mt-10 flex items-center justify-between border-t border-slate-700/40 pt-5 text-[11px] text-slate-400">
              <span>© {new Date().getFullYear()} LAN Messenger</span>
              <span>{footerRightText}</span>
            </footer>
          </aside>

          {/* Shared Right Form Container */}
          <section className="flex flex-col justify-center p-6 sm:p-10 lg:col-span-7">
            <div className="mx-auto w-full max-w-lg">{children}</div>
          </section>
        </div>
      </div>
    </main>
  );
}
