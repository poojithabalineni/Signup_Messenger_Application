import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  UserRound,
  X,
} from "lucide-react";
import api from "../api";
import { AuthLayout } from "../components/AuthLayout";
import { BRAND } from "../config/brand";
import { FormInput } from "../components/FormInput";
import { PasswordInput } from "../components/PasswordInput";
import GoogleSignInButton from "../components/GoogleSignInButton";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

const OAUTH_ERROR_MESSAGES = {
  cancelled: "Google sign-in was cancelled. You can try again anytime.",
  google_unavailable: "Google sign-in is temporarily unavailable. Please sign in with your email and password.",
  invalid_state: "Your Google sign-in session expired. Please try again.",
  email_unverified: "Your Google email address must be verified before signing in.",
  email_unverified_link: "An account with this email already exists and isn't verified yet. Please sign in with your password first.",
  oauth_failed: "Unable to complete Google sign-in. Please try again.",
};

export default function Login({ onLogin }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [form, setForm] = useState({ email_or_username: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [oauthBusy, setOauthBusy] = useState(false);
  const [registered, setRegistered] = useState(
    Boolean(location.state?.registered || location.state?.passwordReset || location.state?.accountRecovered)
  );
  const statusMessage = location.state?.passwordReset
    ? "Password reset successfully. You can sign in with your new password."
    : location.state?.accountRecovered
      ? "Account recovered successfully. You can sign in now."
      : "Account created successfully. You can sign in now.";

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const ticket = params.get("oauth_ticket");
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
    api
      .post("/auth/google/exchange", { ticket })
      .then(({ data }) => {
        if (!cancelled) {
          onLogin(data);
          navigate("/", { replace: true });
        }
      })
      .catch((requestError) => {
        if (!cancelled) {
          setError(
            extractApiErrorMessage(
              requestError,
              "Google sign-in session expired. Please try again."
            )
          );
          navigate(location.pathname, { replace: true });
        }
      })
      .finally(() => {
        if (!cancelled) setOauthBusy(false);
      });

    return () => {
      cancelled = true;
    };
  }, [location.search, location.pathname, navigate, onLogin]);

  const submit = async (event) => {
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
      setError(
        extractApiErrorMessage(
          requestError,
          "Could not sign in. Check your connection and try again."
        )
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout>
      <div className="mb-6">
        <h2 className="text-xl font-semibold tracking-tight text-[#e9edef]">
          {BRAND.loginHeading}
        </h2>
        <p className="mt-1 text-sm text-[#8696a0]">
          {BRAND.loginSubtitle}
        </p>
      </div>

      {registered && (
        <div
          role="status"
          className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-[#00a884]/35 bg-[#0a332c]/60 px-3.5 py-2.5 text-sm text-[#b9f6e5]"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 size={16} className="shrink-0 text-[#00a884]" />
            <span>{statusMessage}</span>
          </div>
          <button
            type="button"
            onClick={() => setRegistered(false)}
            aria-label="Dismiss success message"
            className="rounded-lg p-1 text-[#8696a0] transition-colors hover:text-[#e9edef]"
          >
            <X size={15} />
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mb-5 flex items-start gap-2 rounded-xl border border-rose-500/40 bg-rose-950/40 px-3.5 py-2.5 text-sm text-rose-200"
        >
          <AlertCircle size={16} className="mt-0.5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {oauthBusy && (
        <div
          role="status"
          className="mb-5 flex items-center gap-2.5 rounded-xl border border-[#00a884]/35 bg-[#0a332c]/60 px-3.5 py-2.5 text-sm text-[#b9f6e5]"
        >
          <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#b9f6e5]/30 border-t-[#00a884]" />
          <span>Completing Google sign-in…</span>
        </div>
      )}

      <form onSubmit={submit} className="space-y-4">
        <FormInput
          id="loginIdentifier"
          label="Email or Username"
          type="text"
          autoComplete="username"
          placeholder="you@example.com or username"
          value={form.email_or_username}
          onChange={(event) => {
            setForm((prev) => ({ ...prev, email_or_username: event.target.value }));
            if (error) setError("");
          }}
          icon={<UserRound size={16} />}
          required
        />

        <PasswordInput
          id="loginPassword"
          label="Password"
          value={form.password}
          onChange={(event) => {
            setForm((prev) => ({ ...prev, password: event.target.value }));
            if (error) setError("");
          }}
          placeholder="Enter your password"
          autoComplete="current-password"
          showStrength={false}
          required
        />

        <div className="flex items-center justify-between text-xs pt-0.5">
          <Link
            to="/forgot-password"
            className="font-medium text-[#00a884] transition-colors hover:text-[#06cf9c]"
          >
            Forgot password?
          </Link>
          <Link
            to="/account-recovery"
            className="font-medium text-[#8696a0] transition-colors hover:text-[#e9edef]"
          >
            Account recovery
          </Link>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="wa-auth-primary inline-flex w-full items-center justify-center gap-2 rounded-xl px-5 py-2.5 text-sm font-semibold transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <>
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-[#111b21]/30 border-t-[#111b21]" />
              Signing in…
            </>
          ) : (
            <>
              Sign In
              <ArrowRight size={16} />
            </>
          )}
        </button>
      </form>

      <GoogleSignInButton intent="login" />

      <p className="mt-6 text-center text-sm text-[#8696a0]">
        New here?{" "}
        <Link
          to="/register"
          className="font-semibold text-[#00a884] transition-colors hover:text-[#06cf9c]"
        >
          Create Account
        </Link>
      </p>
    </AuthLayout>
  );
}
