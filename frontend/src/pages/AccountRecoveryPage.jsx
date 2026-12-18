import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  KeyRound,
  LockOpen,
  Mail,
  ShieldAlert,
  UserRound,
} from "lucide-react";
import { AuthLayout } from "../components/AuthLayout";
import { FormInput } from "../components/FormInput";
import { PasswordInput } from "../components/PasswordInput";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

export default function AccountRecoveryPage() {
  const navigate = useNavigate();
  const [step, setStep] = useState(1); // 1: identify, 2: verify ownership, 3: complete
  const [identifier, setIdentifier] = useState("");
  const [recoveryData, setRecoveryData] = useState(null);
  const [emailCode, setEmailCode] = useState("");
  const [verifyMode, setVerifyMode] = useState("security_answer"); // security_answer | recovery_code
  const [securityAnswer, setSecurityAnswer] = useState("");
  const [recoveryCode, setRecoveryCode] = useState("");
  const [recoveryToken, setRecoveryToken] = useState("");
  const [verifiedInfo, setVerifiedInfo] = useState(null);
  const [unlockOnly, setUnlockOnly] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const initiate = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      const data = await authService.initiateRecovery(identifier.trim());
      setRecoveryData(data);
      setSuccess(data.message);
      setStep(2);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Could not initiate account recovery."));
    } finally {
      setLoading(false);
    }
  };

  const verify = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    setSuccess("");
    try {
      const data = await authService.verifyRecovery({
        recovery_id: recoveryData.recovery_id,
        email_code: emailCode.trim(),
        security_answer: verifyMode === "security_answer" ? securityAnswer.trim() : undefined,
        recovery_code: verifyMode === "recovery_code" ? recoveryCode.trim() : undefined,
      });
      setRecoveryToken(data.recovery_token);
      setVerifiedInfo(data);
      setSuccess(data.message);
      setStep(3);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Ownership verification failed."));
    } finally {
      setLoading(false);
    }
  };

  const complete = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");
    if (!unlockOnly && newPassword !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const data = await authService.completeRecovery({
        recovery_token: recoveryToken,
        new_password: unlockOnly ? undefined : newPassword,
        confirm_password: unlockOnly ? undefined : confirmPassword,
        unlock_only: unlockOnly,
      });
      setSuccess(data.message || "Account recovered.");
      setTimeout(() => {
        navigate("/login", { state: { accountRecovered: true } });
      }, 1200);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Could not complete account recovery."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthLayout
      badgeText="Account Recovery"
      headline="Locked out or compromised?"
      subheadline="Verify ownership with your registered email plus your security question or a backup recovery code to unlock your account and sign out all devices."
      highlights={[
        {
          icon: <ShieldAlert size={17} />,
          title: "Two-Factor Ownership Check",
          description: "Requires both email verification and your security answer or backup code.",
        },
        {
          icon: <LockOpen size={17} />,
          title: "Immediate Session Protection",
          description: "Clears lockouts and revokes all active refresh tokens upon verification.",
        },
      ]}
    >
      <div className="mb-6">
        <p className="text-xs font-semibold tracking-widest text-sky-400 uppercase">
          Recovery Step {step} of 3
        </p>
        <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-white">
          {step === 1 ? "Find Your Account" : step === 2 ? "Verify Ownership" : "Restore Account Access"}
        </h2>
        <p className="mt-1.5 text-sm text-slate-400">
          {step === 1 && "Enter your registered email or username to begin recovery."}
          {step === 2 && `Confirm the code sent to ${recoveryData?.email_masked || "your email"} and your second factor.`}
          {step === 3 && `Verified @${verifiedInfo?.username}. Choose whether to reset your password or sign in now.`}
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
        <form onSubmit={initiate} className="space-y-5">
          <FormInput
            id="recoveryIdentifier"
            label="Email or Username"
            type="text"
            placeholder="you@example.com or username"
            value={identifier}
            onChange={(e) => { setIdentifier(e.target.value); if (error) setError(""); }}
            icon={<UserRound size={16} />}
            required
          />
          <button
            type="submit"
            disabled={loading || !identifier.trim()}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Starting recovery..." : <>Continue <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      {step === 2 && (
        <form onSubmit={verify} className="space-y-4">
          <FormInput
            id="recoveryEmailCode"
            label="Email Verification Code"
            type="text"
            inputMode="numeric"
            maxLength={6}
            placeholder="6-digit code"
            value={emailCode}
            onChange={(e) => { setEmailCode(e.target.value.replace(/\D/g, "").slice(0, 6)); if (error) setError(""); }}
            icon={<Mail size={16} />}
            required
          />

          <div className="flex gap-2 rounded-xl border border-slate-800 bg-slate-900/50 p-1 text-xs">
            <button
              type="button"
              onClick={() => setVerifyMode("security_answer")}
              className={`flex-1 rounded-lg px-3 py-2 font-medium transition ${verifyMode === "security_answer" ? "bg-sky-500/20 text-sky-300" : "text-slate-400 hover:text-slate-200"}`}
            >
              Security Question
            </button>
            <button
              type="button"
              onClick={() => setVerifyMode("recovery_code")}
              className={`flex-1 rounded-lg px-3 py-2 font-medium transition ${verifyMode === "recovery_code" ? "bg-sky-500/20 text-sky-300" : "text-slate-400 hover:text-slate-200"}`}
            >
              Backup Recovery Code
            </button>
          </div>

          {verifyMode === "security_answer" ? (
            <div className="space-y-2">
              {recoveryData?.security_question && (
                <p className="rounded-lg border border-slate-800/80 bg-slate-900/40 px-3 py-2 text-xs text-slate-300">
                  Question: <span className="font-medium text-white">{recoveryData.security_question}</span>
                </p>
              )}
              <FormInput
                id="recoverySecurityAnswer"
                label="Security Answer"
                type="text"
                placeholder="Enter your security answer"
                value={securityAnswer}
                onChange={(e) => { setSecurityAnswer(e.target.value); if (error) setError(""); }}
                icon={<KeyRound size={16} />}
                required
              />
            </div>
          ) : (
            <FormInput
              id="recoveryBackupCode"
              label="Backup Recovery Code"
              type="text"
              placeholder="XXXX-XXXX"
              value={recoveryCode}
              onChange={(e) => { setRecoveryCode(e.target.value.toUpperCase()); if (error) setError(""); }}
              icon={<KeyRound size={16} />}
              required
            />
          )}

          <button
            type="submit"
            disabled={loading || emailCode.length !== 6}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Verifying ownership..." : <>Verify Ownership <ArrowRight size={17} /></>}
          </button>
        </form>
      )}

      {step === 3 && (
        <form onSubmit={complete} className="space-y-4">
          <label className="flex items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-900/50 px-3.5 py-2.5 text-sm text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={unlockOnly}
              onChange={(e) => setUnlockOnly(e.target.checked)}
              className="rounded border-slate-700"
            />
            Keep my current password (unlock account only)
          </label>

          {!unlockOnly && (
            <>
              <PasswordInput
                id="recoveryNewPassword"
                label="New Password"
                value={newPassword}
                onChange={(e) => { setNewPassword(e.target.value); if (error) setError(""); }}
                placeholder="Create a strong new password"
                autoComplete="new-password"
                showStrength
                required
              />
              <PasswordInput
                id="recoveryConfirmPassword"
                label="Confirm New Password"
                value={confirmPassword}
                onChange={(e) => { setConfirmPassword(e.target.value); if (error) setError(""); }}
                placeholder="Repeat your new password"
                autoComplete="new-password"
                showStrength={false}
                required
              />
            </>
          )}

          <button
            type="submit"
            disabled={loading}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500 disabled:opacity-60"
          >
            {loading ? "Completing recovery..." : <>Complete Recovery <ArrowRight size={17} /></>}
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
