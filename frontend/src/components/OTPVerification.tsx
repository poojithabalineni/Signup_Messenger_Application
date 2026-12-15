import { useEffect, useState } from "react";
import { CheckCircle2, KeyRound, Mail, RefreshCw, Send } from "lucide-react";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";

export interface OTPVerificationProps {
  email: string;
  emailValid: boolean;
  verified: boolean;
  onVerifiedChange: (verified: boolean) => void;
}

export function OTPVerification({
  email,
  emailValid,
  verified,
  onVerifiedChange,
}: OTPVerificationProps) {
  const [otp, setOtp] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const [statusMessage, setStatusMessage] = useState("");
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    setOtp("");
    setOtpSent(false);
    setCooldown(0);
    setStatusMessage("");
    setErrorMessage("");
    onVerifiedChange(false);
  }, [email]);

  useEffect(() => {
    if (cooldown <= 0) return;
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  const handleSendOtp = async () => {
    if (!emailValid || sending || cooldown > 0) return;
    setSending(true);
    setErrorMessage("");
    setStatusMessage("");
    try {
      const response = await authService.sendOtp({ email: email.trim().toLowerCase() });
      setOtpSent(true);
      onVerifiedChange(false);
      setCooldown(response.resend_cooldown_seconds ?? 30);
      setStatusMessage(response.message);
    } catch (error) {
      setErrorMessage(extractApiErrorMessage(error, "Could not send verification code."));
    } finally {
      setSending(false);
    }
  };

  const handleVerifyOtp = async () => {
    const cleanedOtp = otp.trim();
    if (!/^\d{6}$/.test(cleanedOtp)) {
      setErrorMessage("Please enter the 6-digit verification code.");
      return;
    }
    setVerifying(true);
    setErrorMessage("");
    setStatusMessage("");
    try {
      const response = await authService.verifyOtp({
        email: email.trim().toLowerCase(),
        otp: cleanedOtp,
      });
      onVerifiedChange(Boolean(response.verified ?? true));
      setStatusMessage(response.message);
    } catch (error) {
      onVerifiedChange(false);
      setErrorMessage(extractApiErrorMessage(error, "Invalid or expired verification code."));
    } finally {
      setVerifying(false);
    }
  };

  return (
    <div className="space-y-3 rounded-2xl border border-slate-800/90 bg-slate-900/55 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-200">
          <Mail size={15} className="text-sky-400" />
          <span>Email Verification</span>
        </div>

        {verified ? (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/35 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
            <CheckCircle2 size={13} />
            Verified
          </span>
        ) : (
          <button
            type="button"
            onClick={handleSendOtp}
            disabled={!emailValid || sending || cooldown > 0}
            className="inline-flex items-center gap-1.5 rounded-xl border border-sky-500/35 bg-sky-500/15 px-3 py-1.5 text-xs font-semibold text-sky-300 transition-colors hover:bg-sky-500/25 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {sending ? (
              <>
                <RefreshCw size={13} className="animate-spin" />
                Sending...
              </>
            ) : cooldown > 0 ? (
              <>Resend OTP in {cooldown}s</>
            ) : otpSent ? (
              <>
                <RefreshCw size={13} />
                Resend OTP
              </>
            ) : (
              <>
                <Send size={13} />
                Send OTP
              </>
            )}
          </button>
        )}
      </div>

      {!verified && otpSent && (
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <div className="flex flex-1 items-center gap-2 rounded-xl border border-slate-700/80 bg-slate-950/70 px-3 py-2 focus-within:border-sky-400 focus-within:ring-2 focus-within:ring-sky-400/20">
            <KeyRound size={15} className="shrink-0 text-slate-400" />
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={otp}
              onChange={(e) => {
                setOtp(e.target.value.replace(/\D/g, "").slice(0, 6));
                if (errorMessage) setErrorMessage("");
              }}
              placeholder="Enter 6-digit OTP"
              aria-label="Email verification OTP"
              className="w-full bg-transparent text-sm tracking-[0.25em] text-slate-100 placeholder-slate-500 placeholder:tracking-normal focus:outline-none"
            />
          </div>

          <button
            type="button"
            onClick={handleVerifyOtp}
            disabled={verifying || otp.length !== 6}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-sky-500 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {verifying ? "Verifying..." : "Verify OTP"}
          </button>
        </div>
      )}

      {statusMessage && (
        <p
          role="status"
          className={`text-xs font-medium ${verified ? "text-emerald-400" : "text-sky-300"}`}
        >
          {statusMessage}
        </p>
      )}

      {errorMessage && (
        <p role="alert" className="text-xs font-medium text-rose-400">
          {errorMessage}
        </p>
      )}
    </div>
  );
}
