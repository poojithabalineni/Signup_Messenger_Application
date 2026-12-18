import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  ShieldCheck,
  UserRound,
  Wifi,
  X,
} from "lucide-react";
import { AuthLayout } from "../components/AuthLayout";
import { FormInput } from "../components/FormInput";
import { PasswordInput } from "../components/PasswordInput";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

export default function Login({ onLogin }) {
  const location = useLocation();
  const [form, setForm] = useState({ email_or_username: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [registered, setRegistered] = useState(
    Boolean(location.state?.registered || location.state?.passwordReset || location.state?.accountRecovered)
  );
  const statusMessage = location.state?.passwordReset
    ? "Password reset successfully. You can sign in with your new password."
    : location.state?.accountRecovered
      ? "Account recovered successfully. You can sign in now."
      : "Account created successfully. You can sign in now.";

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
    <AuthLayout
      badgeText="Private Network Workspace"
      headline="Good conversations stay close."
      subheadline="Sign in to access your encrypted conversations, real-time group chats, and shared files."
      highlights={[
        {
          icon: <ShieldCheck size={17} />,
          title: "JWT-Authenticated Sessions",
          description: "Protected access tokens with PostgreSQL-backed refresh sessions.",
        },
        {
          icon: <Wifi size={17} />,
          title: "Real-Time WebSocket Messaging",
          description: "Instant message delivery, typing indicators, and read receipts.",
        },
      ]}
    >
      <div className="mb-7">
        <p className="text-xs font-semibold tracking-widest text-sky-400 uppercase">
          Welcome Back
        </p>
        <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-white sm:text-3xl">
          Sign In to Your Account
        </h2>
        <p className="mt-1.5 text-sm text-slate-400">
          Your conversations are right where you left them.
        </p>
      </div>

      {registered && (
        <div
          role="status"
          className="mb-5 flex items-center justify-between gap-3 rounded-xl border border-emerald-500/35 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-200"
        >
          <div className="flex items-center gap-2.5">
            <CheckCircle2 size={18} className="shrink-0 text-emerald-400" />
            <span>{statusMessage}</span>
          </div>
          <button
            type="button"
            onClick={() => setRegistered(false)}
            aria-label="Dismiss success message"
            className="rounded-lg p-1 text-emerald-300/80 transition-colors hover:bg-emerald-500/15 hover:text-emerald-200"
          >
            <X size={16} />
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="mb-5 flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/35 px-4 py-3 text-sm text-rose-200"
        >
          <AlertCircle size={18} className="mt-0.5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={submit} className="space-y-5">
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

        <div className="flex items-center justify-between text-xs">
          <Link
            to="/forgot-password"
            className="font-medium text-sky-400 transition-colors hover:text-sky-300"
          >
            Forgot password?
          </Link>
          <Link
            to="/account-recovery"
            className="font-medium text-slate-400 transition-colors hover:text-sky-300"
          >
            Account recovery
          </Link>
        </div>

        <button
          type="submit"
          disabled={loading}
          className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all duration-200 hover:from-sky-400 hover:to-blue-500 focus:outline-none focus:ring-2 focus:ring-sky-400/50 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? (
            <>
              <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
              Signing you in...
            </>
          ) : (
            <>
              Sign In
              <ArrowRight size={17} />
            </>
          )}
        </button>
      </form>

      <div className="mt-6 flex items-center justify-center gap-2 rounded-xl border border-slate-800/80 bg-slate-900/45 px-4 py-2.5 text-xs text-slate-400">
        <ShieldCheck size={15} className="shrink-0 text-sky-400" />
        <span>Your account and messages stay protected on your network.</span>
      </div>

      <p className="mt-6 text-center text-sm text-slate-400">
        New to LAN Messenger?{" "}
        <Link
          to="/register"
          className="font-semibold text-sky-400 transition-colors hover:text-sky-300"
        >
          Create an Account
        </Link>
      </p>
    </AuthLayout>
  );
}
