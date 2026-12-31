import React from "react";
import ThemeToggle from "./ThemeToggle";
import { useTheme } from "../context/ThemeContext";
import { BRAND } from "../config/brand";

export interface AuthHighlight {
  icon: React.ReactNode;
  title: string;
  description: string;
}

export interface AuthLayoutProps {
  badgeText?: string;
  headline?: string;
  subheadline?: string;
  highlights?: AuthHighlight[];
  footerRightText?: string;
  children: React.ReactNode;
}

/**
 * Minimal, centered authentication shell for Ocnora Connect supporting synchronized
 * global dark/light themes across Sign In, Create Account, Forgot Password, and Recovery.
 */
export function AuthLayout({ children }: AuthLayoutProps) {
  const { dark, toggleTheme } = useTheme();

  return (
    <main className={`wa-auth-page ${dark ? "dark" : "light"} relative min-h-screen overflow-x-hidden px-4 py-12 sm:px-6 flex flex-col items-center justify-center`}>
      {/* Top-right global theme toggle */}
      <div className="wa-auth-theme-toggle">
        <ThemeToggle dark={dark} onToggle={toggleTheme} />
      </div>

      <div className="w-full max-w-[460px]">
        {/* Official Ocnora Connect Brand Header */}
        <header className="mb-6 flex flex-col items-center text-center">
          <img
            src="/ocnora-connect-icon.svg"
            alt={BRAND.name}
            className="mb-3 h-12 w-12 rounded-2xl shadow-lg"
          />
          <h1 className="wa-auth-title text-xl font-semibold tracking-tight">
            {BRAND.name}
          </h1>
          <p className="wa-auth-subtitle mt-0.5 text-xs font-medium">
            {BRAND.description}
          </p>
          <p className="mt-1 text-xs font-semibold text-[#00a884]">
            {BRAND.tagline}
          </p>
          <p className="wa-auth-subtitle mt-1 text-[11px] tracking-wide opacity-85">
            {BRAND.pillars}
          </p>
        </header>

        {/* Centered Auth Card */}
        <section className="wa-auth-card rounded-2xl p-6 sm:p-8">
          {children}
        </section>

        <footer className="wa-auth-footer mt-5 text-center text-[11px] space-y-1">
          <p>{BRAND.securityNote}</p>
          <p>© {new Date().getFullYear()} {BRAND.name} · {BRAND.company}</p>
        </footer>
      </div>
    </main>
  );
}
