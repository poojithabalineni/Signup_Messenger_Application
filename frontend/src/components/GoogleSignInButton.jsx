import { useState } from "react";

/**
 * Standard Google OAuth 2.0 / OpenID Connect button following Google branding guidelines.
 * Launches the backend Authorization Code flow with PKCE (/api/auth/google/login),
 * which opens Google's official account-selection screen.
 */
function GoogleLogo() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true" style={{ flexShrink: 0 }}>
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.79-.07-1.54-.19-2.27h-11.3v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
      />
      <path
        fill="#34A853"
        d="M12.255 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96h-3.98v3.09C3.515 21.3 7.565 24 12.255 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.525 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62h-3.98a11.86 11.86 0 000 10.76l3.98-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12.255 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C18.205 1.19 15.495 0 12.255 0c-4.69 0-8.74 2.7-10.71 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
      />
    </svg>
  );
}

export default function GoogleSignInButton({ intent = "login" }) {
  const [loading, setLoading] = useState(false);

  const label = intent === "signup" ? "Sign up with Google" : "Continue with Google";

  const handleClick = () => {
    if (loading) return;
    setLoading(true);
    window.location.assign(`/api/auth/google/login?intent=${encodeURIComponent(intent)}`);
  };

  return (
    <div style={{ marginTop: 18, display: "flex", flexDirection: "column", gap: 14 }}>
      <div
        style={{
          width: "100%",
          display: "flex",
          alignItems: "center",
          gap: 12,
          fontSize: 11.5,
          letterSpacing: "0.08em",
          color: "#8696a0",
        }}
      >
        <span style={{ flex: 1, height: 1, background: "rgba(134,150,160,0.25)" }} />
        <span>OR</span>
        <span style={{ flex: 1, height: 1, background: "rgba(134,150,160,0.25)" }} />
      </div>

      <button
        type="button"
        onClick={handleClick}
        disabled={loading}
        aria-busy={loading}
        className="w-full inline-flex items-center justify-center gap-3 rounded-xl border border-[#dadce0] bg-white px-4 py-2.5 text-sm font-medium text-[#1f1f1f] shadow-sm transition-all duration-150 hover:bg-[#f8f9fa] hover:border-[#c6c9ce] hover:shadow active:bg-[#f1f3f4] focus:outline-none focus:ring-2 focus:ring-[#4285F4]/40 disabled:cursor-wait disabled:opacity-80"
      >
        {loading ? (
          <span
            className="h-[18px] w-[18px] animate-spin rounded-full border-2 border-[#dadce0] border-t-[#4285F4]"
            aria-hidden="true"
          />
        ) : (
          <GoogleLogo />
        )}
        <span>{loading ? "Redirecting to Google…" : label}</span>
      </button>
    </div>
  );
}
