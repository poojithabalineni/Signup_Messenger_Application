import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AlertCircle, ArrowRight, CheckCircle2, Smartphone, UserRound, X } from "lucide-react";
import api from "../api";
import { AuthLayout } from "../components/AuthLayout";
import { BRAND } from "../config/brand";
import { FormInput } from "../components/FormInput";
import { PasswordInput } from "../components/PasswordInput";
import GoogleSignInButton from "../components/GoogleSignInButton";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

const OAUTH_ERROR_MESSAGES = {
  cancelled: "Sign-in was cancelled. You can try again.",
  invalid_state: "The sign-in session expired. Please try again.",
  email_unverified_link: "An account with this email already exists but is not verified. Sign in with your password first.",
  apple_unavailable: "Apple Sign-In is not configured on this server. Add the Apple Services ID, Team ID, Key ID and private key.",
  microsoft_unavailable: "Microsoft Sign-In is not configured on this server.",
  oauth_failed: "Unable to complete sign-in. Please try again.",
};

function AppleLogo() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" aria-hidden="true" className="shrink-0">
      <path fill="#111111" d="M17.05 12.54c.02-2.28 1.87-3.38 1.96-3.44a4.2 4.2 0 0 0-3.31-1.79c-1.39-.15-2.74.83-3.45.83-.73 0-1.84-.81-3.03-.79a4.48 4.48 0 0 0-3.77 2.31c-1.63 2.82-.41 6.97 1.15 9.25.78 1.12 1.69 2.38 2.89 2.33 1.16-.05 1.6-.75 3-.75 1.39 0 1.79.75 3.02.72 1.25-.02 2.04-1.13 2.79-2.26a9.9 9.9 0 0 0 1.27-2.59 4.08 4.08 0 0 1-5.52-3.82ZM14.78 5.82A4.06 4.06 0 0 0 15.71 2a4.14 4.14 0 0 0-2.72 1.43A3.84 3.84 0 0 0 12.03 6a3.43 3.43 0 0 0 2.75-.18Z" />
    </svg>
  );
}

function MicrosoftLogo() {
  return (
    <svg width="19" height="19" viewBox="0 0 23 23" aria-hidden="true" className="shrink-0">
      <rect width="10" height="10" fill="#f25022" />
      <rect x="12" width="10" height="10" fill="#7fba00" />
      <rect y="12" width="10" height="10" fill="#00a4ef" />
      <rect x="12" y="12" width="10" height="10" fill="#ffb900" />
    </svg>
  );
}

export default function Login({ onLogin }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [form, setForm] = useState({ email_or_username: "", password: "" });
  const [phoneMode, setPhoneMode] = useState(false);
  const [phoneStep, setPhoneStep] = useState("number");
  const [phoneForm, setPhoneForm] = useState({ countryCode: "+91", phone: "", code: "" });
  const [resendSeconds, setResendSeconds] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [oauthBusy, setOauthBusy] = useState(false);
  const [registered, setRegistered] = useState(
    Boolean(location.state?.registered || location.state?.passwordReset || location.state?.accountRecovered)
  );

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setInterval(() => setResendSeconds((seconds) => Math.max(0, seconds - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [resendSeconds]);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const ticket = params.get("oauth_ticket");
    const provider = params.get("provider");
    const authError = params.get("auth_error");

    if (authError) {
      setError(OAUTH_ERROR_MESSAGES[authError] || OAUTH_ERROR_MESSAGES.oauth_failed);
      navigate(location.pathname, { replace: true });
      return;
    }
    if (!ticket) return;

    let cancelled = false;
    setOauthBusy(true);
    setError("");
    api.post(provider ? `/auth/${provider}/exchange` : "/auth/google/exchange", { ticket })
      .then(({ data }) => {
        if (!cancelled) {
          onLogin(data);
          navigate("/", { replace: true });
        }
      })
      .catch((requestError) => {
        if (!cancelled) {
          setError(extractApiErrorMessage(requestError, "Sign-in session expired. Please try again."));
          navigate(location.pathname, { replace: true });
        }
      })
      .finally(() => {
        if (!cancelled) setOauthBusy(false);
      });
    return () => { cancelled = true; };
  }, [location.search, location.pathname, navigate, onLogin]);

  const submitPasswordLogin = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const data = await authService.login({
        email_or_username: form.email_or_username.trim(),
        password: form.password,
      });
      onLogin(data);
    } catch (requestError) {
      setError(extractApiErrorMessage(requestError, "Could not sign in. Check your connection and try again."));
    } finally {
      setLoading(false);
    }
  };

  const sendPhoneOtp = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await authService.sendPhoneOtp({
        country_code: phoneForm.countryCode,
        phone: phoneForm.phone,
      });
      setPhoneStep("verify");
      setResendSeconds(data.resend_cooldown_seconds || 30);
    } catch (requestError) {
      setError(extractApiErrorMessage(requestError, "Could not send the SMS code."));
    } finally {
      setLoading(false);
    }
  };

  const verifyPhoneOtp = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await authService.verifyPhoneOtp({
        country_code: phoneForm.countryCode,
        phone: phoneForm.phone,
        code: phoneForm.code,
      });
      onLogin(data);
      navigate("/", { replace: true });
    } catch (requestError) {
      setError(extractApiErrorMessage(requestError, "Phone verification failed."));
    } finally {
      setLoading(false);
    }
  };

  const providerClass = "relative h-12 w-full inline-flex items-center justify-center rounded-xl border border-[#dfe3e6] bg-white px-12 text-sm font-semibold text-[#1f1f1f] shadow-[0_1px_2px_rgba(0,0,0,0.04)] transition-all duration-150 hover:border-[#c8cdd1] hover:bg-[#f8f9fa] active:bg-[#f1f3f4] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#4285F4]/35 focus-visible:ring-offset-2 focus-visible:ring-offset-[#111b21] disabled:cursor-wait disabled:opacity-70";

  return (
    <AuthLayout>
      <div className="mb-6">
        <h2 className="text-xl font-semibold tracking-tight text-[#e9edef]">{BRAND.loginHeading}</h2>
        <p className="mt-1 text-sm text-[#8696a0]">{BRAND.loginSubtitle}</p>
      </div>

      {registered && (
        <div role="status" className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-[#00a884]/35 bg-[#0a332c]/60 px-3.5 py-2.5 text-sm text-[#b9f6e5]">
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="shrink-0 text-[#00a884]" />
            <span>{location.state?.passwordReset ? "Password reset successfully." : location.state?.accountRecovered ? "Account recovered successfully." : "Account created successfully."}</span>
          </div>
          <button type="button" onClick={() => setRegistered(false)} aria-label="Dismiss success message" className="rounded-lg p-1 text-[#8696a0] hover:text-[#e9edef]"><X size={15} /></button>
        </div>
      )}

      {error && (
        <div role="alert" className="mb-5 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-sm text-rose-200">
          <AlertCircle size={16} className="mt-0.5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {oauthBusy && (
        <div role="status" className="mb-5 flex items-center gap-2.5 rounded-xl border border-[#00a884]/35 bg-[#0a332c]/60 px-3.5 py-2.5 text-sm text-[#b9f6e5]">
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#b9f6e5]/30 border-t-[#00a884]" />
          <span>Completing sign-in…</span>
        </div>
      )}

      {phoneMode ? (
        <div className="space-y-4">
          <button type="button" onClick={() => { setPhoneMode(false); setPhoneStep("number"); setError(""); }} className="text-sm font-medium text-[#8696a0] hover:text-[#e9edef]">
            ← Back to password sign-in
          </button>
          {phoneStep === "number" ? (
            <>
              <div>
                <h3 className="text-lg font-semibold text-[#e9edef]">Continue with phone number</h3>
                <p className="mt-1 text-sm text-[#8696a0]">We’ll send a verification code by SMS.</p>
              </div>
              <div className="grid grid-cols-[112px_1fr] gap-2">
                <div className="flex flex-col gap-1.5">
                  <label htmlFor="phoneCountry" className="text-xs font-medium tracking-wide text-slate-300">Country</label>
                  <select
                    id="phoneCountry"
                    value={phoneForm.countryCode}
                    onChange={(event) => setPhoneForm((prev) => ({ ...prev, countryCode: event.target.value }))}
                    className="h-[43px] rounded-xl border border-slate-700/80 bg-slate-900/80 px-3 text-sm text-slate-100 focus:border-sky-400 focus:outline-none"
                  >
                    <option value="+91">🇮🇳 +91</option>
                    <option value="+1">🇺🇸 +1</option>
                    <option value="+44">🇬🇧 +44</option>
                    <option value="+971">🇦🇪 +971</option>
                    <option value="+61">🇦🇺 +61</option>
                  </select>
                </div>
                <FormInput id="phoneNumber" label="Mobile number" inputMode="tel" autoComplete="tel-national" placeholder="98765 43210" value={phoneForm.phone} onChange={(event) => setPhoneForm((prev) => ({ ...prev, phone: event.target.value.replace(/[^\d ]/g, "") }))} required />
              </div>
              <button type="button" onClick={sendPhoneOtp} disabled={loading || phoneForm.phone.replace(/\D/g, "").length < 7} className="wa-auth-primary inline-flex w-full items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60">
                {loading ? "Sending…" : "Send verification code"}
              </button>
            </>
          ) : (
            <>
              <div>
                <h3 className="text-lg font-semibold text-[#e9edef]">Enter verification code</h3>
                <p className="mt-1 text-sm text-[#8696a0]">Code sent to {phoneForm.countryCode} {phoneForm.phone}</p>
              </div>
              <FormInput id="phoneOtp" label="6-digit code" inputMode="numeric" autoComplete="one-time-code" placeholder="000000" value={phoneForm.code} onChange={(event) => setPhoneForm((prev) => ({ ...prev, code: event.target.value.replace(/\D/g, "").slice(0, 6) }))} required />
              <button type="button" onClick={verifyPhoneOtp} disabled={loading || phoneForm.code.length !== 6} className="wa-auth-primary inline-flex w-full items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60">
                {loading ? "Verifying…" : "Verify and sign in"}
              </button>
              <button type="button" onClick={sendPhoneOtp} disabled={loading || resendSeconds > 0} className="w-full text-sm font-medium text-[#00a884] disabled:text-[#8696a0]">
                {resendSeconds > 0 ? `Resend code in ${resendSeconds}s` : "Resend verification code"}
              </button>
            </>
          )}
        </div>
      ) : (
        <>
          <form onSubmit={submitPasswordLogin} className="space-y-4">
            <FormInput id="loginIdentifier" label="Email or Username" type="text" autoComplete="username" placeholder="you@example.com or username" value={form.email_or_username} onChange={(event) => { setForm((prev) => ({ ...prev, email_or_username: event.target.value })); if (error) setError(""); }} icon={<UserRound size={16} />} required />
            <PasswordInput id="loginPassword" label="Password" value={form.password} onChange={(event) => { setForm((prev) => ({ ...prev, password: event.target.value })); if (error) setError(""); }} placeholder="Enter your password" autoComplete="current-password" showStrength={false} required />
            <div className="flex items-center justify-between text-xs pt-0.5">
              <Link to="/forgot-password" className="font-medium text-[#00a884] hover:text-[#06cf9c]">Forgot password?</Link>
              <Link to="/account-recovery" className="font-medium text-[#8696a0] hover:text-[#e9edef]">Account recovery</Link>
            </div>
            <button type="submit" disabled={loading} className="wa-auth-primary inline-flex w-full items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-60">
              {loading ? <><span className="h-4 w-4 animate-spin rounded-full border-2 border-[#111b21]/30 border-t-[#111b21]" />Signing in…</> : <>Sign In<ArrowRight size={16} /></>}
            </button>
          </form>

          <div className="mt-5 space-y-2.5">
            <button type="button" onClick={() => { setPhoneMode(true); setPhoneStep("number"); setError(""); }} className={providerClass}>
              <Smartphone size={19} className="absolute left-4 text-[#1f1f1f]" />
              Continue with Phone Number
            </button>
            <GoogleSignInButton intent="login" />
            <button type="button" onClick={() => { window.location.assign("/api/auth/apple/login?intent=login"); }} className={providerClass}>
              <span className="absolute left-4"><AppleLogo /></span>
              Continue with Apple
            </button>
            <button type="button" onClick={() => { window.location.assign("/api/auth/microsoft/login?intent=login"); }} className={providerClass}>
              <span className="absolute left-4"><MicrosoftLogo /></span>
              Continue with Microsoft
            </button>
          </div>

          <p className="mt-6 text-center text-sm text-[#8696a0]">
            New here? <Link to="/register" className="font-semibold text-[#00a884] hover:text-[#06cf9c]">Create Account</Link>
          </p>
        </>
      )}
    </AuthLayout>
  );
}
