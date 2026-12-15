import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Loader2,
  Mail,
  MessageCircle,
  ShieldCheck,
  Sparkles,
  UserRound,
  X,
} from "lucide-react";
import { FormInput } from "../components/FormInput";
import { OTPVerification } from "../components/OTPVerification";
import { evaluatePasswordRules, PasswordInput } from "../components/PasswordInput";
import { SecurityQuestion } from "../components/SecurityQuestion";
import { extractApiErrorMessage } from "../services/api";
import { authService } from "../services/authService";
import type { RegisterResponse } from "../types/auth";

interface SignupFormState {
  firstName: string;
  lastName: string;
  username: string;
  email: string;
  password: string;
  confirmPassword: string;
  securityQuestion: string;
  securityAnswer: string;
}

type FieldErrors = Partial<Record<keyof SignupFormState | "emailVerified" | "terms", string>>;

const USERNAME_REGEX = /^[A-Za-z0-9_.-]+$/;
const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function SignupPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState<SignupFormState>({
    firstName: "",
    lastName: "",
    username: "",
    email: "",
    password: "",
    confirmPassword: "",
    securityQuestion: "",
    securityAnswer: "",
  });

  const [touched, setTouched] = useState<Partial<Record<keyof SignupFormState, boolean>>>({});
  const [emailVerified, setEmailVerified] = useState(false);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [loading, setLoading] = useState(false);
  const [apiError, setApiError] = useState("");
  const [successData, setSuccessData] = useState<RegisterResponse | null>(null);
  const [legalModal, setLegalModal] = useState<"terms" | "privacy" | null>(null);

  const [usernameStatus, setUsernameStatus] = useState<{
    checking: boolean;
    available: boolean | null;
    message: string;
  }>({ checking: false, available: null, message: "" });

  const updateField =
    (field: keyof SignupFormState) => (event: React.ChangeEvent<HTMLInputElement>) => {
      const value = event.target.value;
      setForm((prev) => ({ ...prev, [field]: value }));
      if (apiError) setApiError("");
    };

  const markTouched = (field: keyof SignupFormState) => () => {
    setTouched((prev) => ({ ...prev, [field]: true }));
  };

  // Real-time username availability check against FastAPI GET /api/auth/check-username
  useEffect(() => {
    const trimmed = form.username.trim();
    if (trimmed.length < 3 || trimmed.length > 30 || !USERNAME_REGEX.test(trimmed)) {
      setUsernameStatus({ checking: false, available: null, message: "" });
      return;
    }

    let cancelled = false;
    setUsernameStatus({ checking: true, available: null, message: "Checking availability..." });

    const timer = window.setTimeout(async () => {
      try {
        const res = await authService.checkUsername(trimmed);
        if (!cancelled) {
          setUsernameStatus({
            checking: false,
            available: res.available,
            message: res.message,
          });
        }
      } catch {
        if (!cancelled) {
          setUsernameStatus({ checking: false, available: null, message: "" });
        }
      }
    }, 350);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [form.username]);

  const emailIsValid = EMAIL_REGEX.test(form.email.trim());

  const validationErrors = useMemo<FieldErrors>(() => {
    const errors: FieldErrors = {};

    if (!form.firstName.trim()) {
      errors.firstName = "First name is required.";
    } else if (form.firstName.trim().length > 50) {
      errors.firstName = "First name must be 50 characters or fewer.";
    }

    if (!form.lastName.trim()) {
      errors.lastName = "Last name is required.";
    } else if (form.lastName.trim().length > 50) {
      errors.lastName = "Last name must be 50 characters or fewer.";
    }

    const username = form.username.trim();
    if (!username) {
      errors.username = "Username is required.";
    } else if (username.length < 3 || username.length > 30) {
      errors.username = "Username must be between 3 and 30 characters.";
    } else if (!USERNAME_REGEX.test(username)) {
      errors.username = "Use only letters, numbers, dots (.), dashes (-), or underscores (_).";
    } else if (usernameStatus.available === false) {
      errors.username = usernameStatus.message || "Username is already taken.";
    }

    const email = form.email.trim();
    if (!email) {
      errors.email = "Email address is required.";
    } else if (!EMAIL_REGEX.test(email)) {
      errors.email = "Please enter a valid email address.";
    }

    if (!emailVerified) {
      errors.emailVerified = "Please verify your email address with the OTP before signing up.";
    }

    const passwordRules = evaluatePasswordRules(form.password);
    const unmetRule = passwordRules.find((rule) => !rule.met);
    if (!form.password) {
      errors.password = "Password is required.";
    } else if (form.password.length > 128) {
      errors.password = "Password must be 128 characters or fewer.";
    } else if (unmetRule) {
      errors.password = `Password requirement not met: ${unmetRule.label.toLowerCase()}.`;
    }

    if (!form.confirmPassword) {
      errors.confirmPassword = "Please confirm your password.";
    } else if (form.password !== form.confirmPassword) {
      errors.confirmPassword = "Passwords do not match.";
    }

    if (!form.securityQuestion) {
      errors.securityQuestion = "Please select a security question.";
    }

    if (!form.securityAnswer.trim()) {
      errors.securityAnswer = "Please provide an answer to your security question.";
    }

    if (!acceptedTerms) {
      errors.terms = "Please accept the Terms of Service and Privacy Policy to continue.";
    }

    return errors;
  }, [form, emailVerified, acceptedTerms, usernameStatus]);

  const visibleError = (field: keyof FieldErrors): string | undefined => {
    if (submitAttempted) return validationErrors[field];
    if (field !== "terms" && field !== "emailVerified" && touched[field]) {
      return validationErrors[field];
    }
    if (field === "confirmPassword" && form.confirmPassword.length > 0) {
      return validationErrors.confirmPassword;
    }
    if (field === "username" && usernameStatus.available === false) {
      return validationErrors.username;
    }
    return undefined;
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitAttempted(true);
    setApiError("");

    if (Object.keys(validationErrors).length > 0) {
      return;
    }

    setLoading(true);
    try {
      const response = await authService.register({
        first_name: form.firstName.trim(),
        last_name: form.lastName.trim(),
        username: form.username.trim(),
        email: form.email.trim().toLowerCase(),
        password: form.password,
        confirm_password: form.confirmPassword,
        security_question: form.securityQuestion,
        security_answer: form.securityAnswer.trim(),
      });
      setSuccessData(response);
    } catch (error) {
      setApiError(
        extractApiErrorMessage(error, "Could not create your account. Please try again.")
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="relative min-h-screen overflow-x-hidden bg-[#070d1a] text-slate-100">
      <div
        aria-hidden="true"
        className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_15%_15%,rgba(56,189,248,0.12),transparent_40%),radial-gradient(circle_at_85%_80%,rgba(59,130,246,0.12),transparent_42%)]"
      />

      <div className="relative mx-auto flex min-h-screen max-w-6xl items-center justify-center px-4 py-8 sm:px-6 lg:px-8">
        <div className="grid w-full overflow-hidden rounded-3xl border border-slate-800/90 bg-[#0b1324]/95 shadow-[0_24px_80px_rgba(2,6,23,0.75)] backdrop-blur-xl lg:grid-cols-12">
          {/* Left Brand Panel */}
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
                  PostgreSQL + Verified Onboarding
                </div>

                <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl">
                  Connect securely with your circle.
                </h1>
                <p className="text-sm leading-relaxed text-slate-300/85">
                  Create your verified LAN Messenger account with real email OTP confirmation,
                  strong password protection, and account recovery.
                </p>
              </div>

              <div className="mt-8 space-y-3.5 border-t border-slate-700/50 pt-7 text-xs text-slate-300">
                <div className="flex items-start gap-3">
                  <ShieldCheck size={17} className="mt-0.5 shrink-0 text-sky-400" />
                  <div>
                    <p className="font-semibold text-slate-100">Verified Email & Security</p>
                    <p className="text-slate-400">
                      Real SMTP OTP verification before account creation in PostgreSQL.
                    </p>
                  </div>
                </div>
                <div className="flex items-start gap-3">
                  <UserRound size={17} className="mt-0.5 shrink-0 text-sky-400" />
                  <div>
                    <p className="font-semibold text-slate-100">Permanent Unique Username</p>
                    <p className="text-slate-400">
                      Your handle is checked live and locked permanently once registered.
                    </p>
                  </div>
                </div>
              </div>
            </div>

            <footer className="relative z-10 mt-10 flex items-center justify-between border-t border-slate-700/40 pt-5 text-[11px] text-slate-400">
              <span>© {new Date().getFullYear()} LAN Messenger</span>
              <span>PostgreSQL · FastAPI · Secure</span>
            </footer>
          </aside>

          {/* Right Form Panel */}
          <section className="p-6 sm:p-10 lg:col-span-7">
            <div className="mx-auto max-w-lg">
              <div className="mb-7">
                <p className="text-xs font-semibold tracking-widest text-sky-400 uppercase">
                  Get Started
                </p>
                <h2 className="mt-1.5 text-2xl font-bold tracking-tight text-white sm:text-3xl">
                  Create Your Account
                </h2>
                <p className="mt-1.5 text-sm text-slate-400">
                  Complete your profile, verify your email, and set up security details.
                </p>
              </div>

              {successData ? (
                <div
                  role="status"
                  className="space-y-5 rounded-2xl border border-emerald-500/35 bg-emerald-950/25 p-6 shadow-lg"
                >
                  <div className="flex items-start gap-3.5">
                    <CheckCircle2 size={24} className="mt-0.5 shrink-0 text-emerald-400" />
                    <div className="space-y-1">
                      <h3 className="text-base font-semibold text-emerald-200">
                        {successData.message}
                      </h3>
                      <p className="text-sm text-slate-300">
                        Welcome,{" "}
                        <span className="font-semibold text-white">
                          {successData.user.full_name}
                        </span>{" "}
                        (<span className="text-sky-300">@{successData.user.username}</span>).
                      </p>
                      {successData.user.email && (
                        <p className="text-xs text-slate-400">
                          Registered email: {successData.user.email}
                        </p>
                      )}
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={() => navigate("/login", { state: { registered: true } })}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all hover:from-sky-400 hover:to-blue-500"
                  >
                    Continue to Sign In
                    <ArrowRight size={17} />
                  </button>
                </div>
              ) : (
                <form onSubmit={handleSubmit} noValidate className="space-y-6">
                  {apiError && (
                    <div
                      role="alert"
                      className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-950/35 px-4 py-3 text-sm text-rose-200"
                    >
                      <AlertCircle size={18} className="mt-0.5 shrink-0 text-rose-400" />
                      <span>{apiError}</span>
                    </div>
                  )}

                  {/* Personal Information */}
                  <fieldset className="space-y-4">
                    <legend className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wider text-sky-300 uppercase">
                      <span className="h-1.5 w-1.5 rounded-full bg-sky-400" />
                      Personal Information
                    </legend>

                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      <FormInput
                        id="firstName"
                        label="First Name"
                        type="text"
                        autoComplete="given-name"
                        placeholder="Jane"
                        value={form.firstName}
                        onChange={updateField("firstName")}
                        onBlur={markTouched("firstName")}
                        error={visibleError("firstName")}
                        icon={<UserRound size={16} />}
                        required
                      />

                      <FormInput
                        id="lastName"
                        label="Last Name"
                        type="text"
                        autoComplete="family-name"
                        placeholder="Doe"
                        value={form.lastName}
                        onChange={updateField("lastName")}
                        onBlur={markTouched("lastName")}
                        error={visibleError("lastName")}
                        icon={<UserRound size={16} />}
                        required
                      />
                    </div>

                    <div>
                      <FormInput
                        id="username"
                        label="Username"
                        type="text"
                        autoComplete="username"
                        placeholder="jane.doe"
                        prefix="@"
                        minLength={3}
                        maxLength={30}
                        value={form.username}
                        onChange={updateField("username")}
                        onBlur={markTouched("username")}
                        error={visibleError("username")}
                        helperText="Username is permanent and cannot be changed after registration."
                        required
                      />
                      {usernameStatus.checking && (
                        <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
                          <Loader2 size={12} className="animate-spin" />
                          {usernameStatus.message}
                        </p>
                      )}
                      {!usernameStatus.checking && usernameStatus.available === true && (
                        <p className="mt-1 flex items-center gap-1.5 text-xs font-medium text-emerald-400">
                          <CheckCircle2 size={13} />
                          {usernameStatus.message}
                        </p>
                      )}
                    </div>

                    <FormInput
                      id="email"
                      label="Email Address"
                      type="email"
                      autoComplete="email"
                      placeholder="jane@example.com"
                      value={form.email}
                      onChange={updateField("email")}
                      onBlur={markTouched("email")}
                      error={visibleError("email")}
                      icon={<Mail size={16} />}
                      required
                    />
                  </fieldset>

                  {/* Email Verification */}
                  <fieldset className="space-y-3 border-t border-slate-800/80 pt-5">
                    <legend className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wider text-sky-300 uppercase">
                      <span className="h-1.5 w-1.5 rounded-full bg-sky-400" />
                      Email Verification
                    </legend>

                    <OTPVerification
                      email={form.email}
                      emailValid={emailIsValid}
                      verified={emailVerified}
                      onVerifiedChange={setEmailVerified}
                    />
                    {visibleError("emailVerified") && (
                      <p role="alert" className="text-xs font-medium text-rose-400">
                        {visibleError("emailVerified")}
                      </p>
                    )}
                  </fieldset>

                  {/* Password Security */}
                  <fieldset className="space-y-4 border-t border-slate-800/80 pt-5">
                    <legend className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wider text-sky-300 uppercase">
                      <span className="h-1.5 w-1.5 rounded-full bg-sky-400" />
                      Password Security
                    </legend>

                    <PasswordInput
                      id="password"
                      label="Password"
                      value={form.password}
                      onChange={updateField("password")}
                      onBlur={markTouched("password")}
                      placeholder="Create a strong password"
                      autoComplete="new-password"
                      showStrength
                      error={visibleError("password")}
                      required
                    />

                    <PasswordInput
                      id="confirmPassword"
                      label="Confirm Password"
                      value={form.confirmPassword}
                      onChange={updateField("confirmPassword")}
                      onBlur={markTouched("confirmPassword")}
                      placeholder="Re-enter your password"
                      autoComplete="new-password"
                      error={visibleError("confirmPassword")}
                      required
                    />
                  </fieldset>

                  {/* Account Recovery */}
                  <fieldset className="space-y-4 border-t border-slate-800/80 pt-5">
                    <legend className="mb-1 flex items-center gap-2 text-xs font-semibold tracking-wider text-sky-300 uppercase">
                      <span className="h-1.5 w-1.5 rounded-full bg-sky-400" />
                      Account Recovery
                    </legend>

                    <SecurityQuestion
                      question={form.securityQuestion}
                      answer={form.securityAnswer}
                      onQuestionChange={(value) => {
                        setForm((prev) => ({ ...prev, securityQuestion: value }));
                        if (apiError) setApiError("");
                      }}
                      onAnswerChange={updateField("securityAnswer")}
                      onAnswerBlur={markTouched("securityAnswer")}
                      questionError={visibleError("securityQuestion")}
                      answerError={visibleError("securityAnswer")}
                    />
                  </fieldset>

                  {/* Terms & Privacy */}
                  <div className="space-y-1.5">
                    <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-slate-300">
                      <input
                        type="checkbox"
                        checked={acceptedTerms}
                        onChange={(e) => setAcceptedTerms(e.target.checked)}
                        className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-900 text-sky-500 focus:ring-sky-400"
                      />
                      <span>
                        I agree to the{" "}
                        <button
                          type="button"
                          onClick={() => setLegalModal("terms")}
                          className="font-medium text-sky-400 underline decoration-sky-400/40 underline-offset-2 hover:text-sky-300"
                        >
                          Terms of Service
                        </button>{" "}
                        and{" "}
                        <button
                          type="button"
                          onClick={() => setLegalModal("privacy")}
                          className="font-medium text-sky-400 underline decoration-sky-400/40 underline-offset-2 hover:text-sky-300"
                        >
                          Privacy Policy
                        </button>
                        .
                      </span>
                    </label>
                    {visibleError("terms") && (
                      <p role="alert" className="text-xs font-medium text-rose-400">
                        {visibleError("terms")}
                      </p>
                    )}
                  </div>

                  {/* Submit Button */}
                  <button
                    type="submit"
                    disabled={loading}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-lg shadow-sky-500/20 transition-all duration-200 hover:from-sky-400 hover:to-blue-500 focus:outline-none focus:ring-2 focus:ring-sky-400/50 disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    {loading ? (
                      <>
                        <span className="h-4 w-4 animate-spin rounded-full border-2 border-white/30 border-t-white" />
                        Creating your account...
                      </>
                    ) : (
                      <>
                        Sign Up
                        <ArrowRight size={17} />
                      </>
                    )}
                  </button>
                </form>
              )}

              <p className="mt-6 text-center text-sm text-slate-400">
                Already have an account?{" "}
                <Link
                  to="/login"
                  className="font-semibold text-sky-400 transition-colors hover:text-sky-300"
                >
                  Sign In
                </Link>
              </p>
            </div>
          </section>
        </div>
      </div>

      {/* Terms & Privacy Modal */}
      {legalModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="legal-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#0d172a] p-6 text-slate-200 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <h3 id="legal-modal-title" className="text-base font-semibold text-white">
                {legalModal === "terms" ? "Terms of Service" : "Privacy Policy"}
              </h3>
              <button
                type="button"
                onClick={() => setLegalModal(null)}
                aria-label="Close dialog"
                className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X size={18} />
              </button>
            </div>
            <div className="mt-4 space-y-3 text-xs leading-relaxed text-slate-300">
              {legalModal === "terms" ? (
                <>
                  <p>
                    By creating a LAN Messenger account, you agree to use the service responsibly
                    and respect the privacy of other network participants.
                  </p>
                  <p>
                    Your username is permanent after registration and uniquely identifies your
                    account.
                  </p>
                </>
              ) : (
                <>
                  <p>
                    Your account information (name, username, verified email, hashed password, and
                    hashed security answer) is stored in PostgreSQL solely for authentication and
                    messaging.
                  </p>
                  <p>
                    Passwords and security answers are hashed on the server with bcrypt and are
                    never stored in plaintext.
                  </p>
                </>
              )}
            </div>
            <div className="mt-5 flex justify-end">
              <button
                type="button"
                onClick={() => setLegalModal(null)}
                className="rounded-xl bg-sky-500 px-4 py-2 text-xs font-semibold text-white hover:bg-sky-400"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </main>
  );
}
