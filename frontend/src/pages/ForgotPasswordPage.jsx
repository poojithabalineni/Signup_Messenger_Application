import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  KeyRound,
  Mail,
  ShieldCheck,
} from "lucide-react";
import { AuthLayout } from "../components/AuthLayout";
import { FormInput } from "../components/FormInput";
import { PasswordInput } from "../components/PasswordInput";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

const PASSWORD_RULES = [
  { label: "At least 8 characters", test: (v) => v.length >= 8 },
  { label: "One uppercase letter", test: (v) => /[A-Z]/.test(v) },
  { label: "One lowercase letter", test: (v) => /[a-z]/.test(v) },
  { label: "One number", test: (v) => /\d/.test(v) },
  { label: "One special character", test: (v) => /[^A-Za-z0-9]/.test(v) },
];

export default function ForgotPasswordPage() {
  const navigate = useNavigate();
  const [step, setStep] = useState(1); // 1: email, 2: otp, 3: reset
  const [email, setEmail] = useState("");
  const [otp, setOtp] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  useEffect(() => {
    if (cooldown <= 0) return undefined;
    const timer = setInterval(() => setCooldown((c) => Math.max(0, c - 1)), 1000);
    return () => clearInterval(timer);
  }, [cooldown]);

  const requestOtp = async (event) => {
    event?.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      const data = await authService.forgotPassword(email.trim());
      setCooldown(data.resend_cooldown_seconds || 30);
      setSuccess(data.message || "If an account exists, a reset code has been sent.");
      setStep(2);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Could not send password reset code."));
    } finally {
      setLoading(false);
    }
  };

  const verifyOtp = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      const data = await authService.verifyForgotPasswordOtp(email.trim(), otp.trim());
      setResetToken(data.reset_token);
      setSuccess("Code verified. Choose a strong new password.");
      setStep(3);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Invalid or expired verification code."));
    } finally {
      setLoading(false);
    }
  };

  const submitNewPassword = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const data = await authService.resetPassword({
        email: email.trim(),
        reset_token: resetToken,
        new_password: newPassword,
        confirm_password: confirmPassword,
      });
      setSuccess(data.message || "Password reset successfully.");
      setTimeout(() => {
        navigate("/login", { state: { passwordReset: true } });
      }, 1200);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to reset password."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      badgeText="Password Reset"
      headline="Regain access securely."
      subheadline="Verify your registered email address with a one-time code to set a new password and sign out old sessions."
      highlights={[
        {
          icon: <Mail size={17} />,
          title: "Email OTP Verification",
          description: "Time-limited 6-digit codes delivered via your configured SMTP service.",
        },
        {
          icon: <ShieldCheck size={17} />,
          title: "Session Invalidation",
          description: "All previous refresh sessions are automatically revoked on password reset.",
        },
      ]}
    >
      <div className="mb-6">
        <p className="text-xs font-semibold tracking-widest text-sky-400 uppercase">
          Step {step} of 3
        </p>
        <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-white">
          {step === 1 ? "Forgot Password" : step === 2 ? "Verify Reset Code" : "Set New Password"}
        </h2>
        <p className="mt-1.5 text-sm text-slate-400">
          {step === 1 && "Enter the email address associated with your account."}
          {step === 2 && `Enter the 6-digit code sent to ${email}.`}
          {step === 3 && "Create a new strong password for your account."}
        </p>
      </div>

      {success && (
        <div role="status" className="mb-5 flex items-start gap-2.5 rounded-xl border border-emerald-500/35 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-200">
          <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-emerald-400" />
          <span>{success}</span>
        </div>
      )}

      {error && (
        <div role="alert" className="mb-5 flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/35 px-4 py-3 text-sm text-rose-200">
          <AlertCircle size={18} className="mt-0.5 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {step === 1 && (
        <form onSubmit={requestOtp} className="space-y-5">
          <FormInput
            id="forgotEmail"
            label="Registered Email"
            type="email"
            autoComplete="email"
            placeholder="you@example.com"
            value={email}
            onChange={(e) => { setEmail(e.target.value); if (error) setError(""); }}
            icon={<Mail size={16} />}
            required
          />
          <button
            type="submit"
            disabled={loading || !email.trim()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Sending code..." : <>Send Reset Code <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      {step === 2 && (
        <form onSubmit={verifyOtp} className="space-y-5">
          <FormInput
            id="forgotOtp"
            label="6-Digit Verification Code"
            type="text"
            inputMode="numeric"
            maxLength={6}
            placeholder="123456"
            value={otp}
            onChange={(e) => { setOtp(e.target.value.replace(/\D/g, "").slice(0, 6)); if (error) setError(""); }}
            icon={<KeyRound size={16} />}
            required
          />
          <button
            type="submit"
            disabled={loading || otp.length !== 6}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Verifying..." : <>Verify Code <ArrowRight size={17} /></>}
          </button>
          <div className="flex items-center justify-between text-xs text-slate-400">
            <button type="button" onClick={() => setStep(1)} className="hover:text-sky-300">
              Change email
            </button>
            <button
              type="button"
              disabled={cooldown > 0 || loading}
              onClick={requestOtp}
              className="font-medium text-sky-400 hover:text-sky-300 disabled:opacity-50"
            >
              {cooldown > 0 ? `Resend in ${cooldown}s` : "Resend code"}
            </button>
          </div>
        </form>
      )}

      {step === 3 && (
        <form onSubmit={submitNewPassword} className="space-y-5">
          <PasswordInput
            id="resetNewPassword"
            label="New Password"
            value={newPassword}
            onChange={(e) => { setNewPassword(e.target.value); if (error) setError(""); }}
            placeholder="Create a strong password"
            autoComplete="new-password"
            showStrength
            required
          />
          <PasswordInput
            id="resetConfirmPassword"
            label="Confirm New Password"
            value={confirmPassword}
            onChange={(e) => { setConfirmPassword(e.target.value); if (error) setError(""); }}
            placeholder="Repeat your new password"
            autoComplete="new-password"
            showStrength={false}
            required
          />
          <ul className="space-y-1.5 rounded-xl border border-slate-800/80 bg-slate-900/45 p-3.5 text-xs">
            {PASSWORD_RULES.map((rule) => {
              const ok = rule.test(newPassword);
              return (
                <li key={rule.label} className={ok ? "text-emerald-400" : "text-slate-400"}>
                  {ok ? "✓" : "•"} {rule.label}
                </li>
              );
            })}
          </ul>
          <button
            type="submit"
            disabled={loading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Resetting password..." : <>Reset Password <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      <p className="mt-6 text-center text-sm text-slate-400">
        <Link to="/login" className="inline-flex items-center gap-1.5 font-semibold text-sky-400 hover:text-sky-300">
          <ArrowLeft size={15} /> Back to Sign In
        </Link>
      </p>
    </AuthLayout>
  );
}
