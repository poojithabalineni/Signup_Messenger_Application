import React, { useMemo, useState } from "react";
import { Check, Eye, EyeOff, LockKeyhole, X } from "lucide-react";

export interface PasswordRule {
  id: string;
  label: string;
  met: boolean;
}

export function evaluatePasswordRules(password: string): PasswordRule[] {
  return [
    { id: "length", label: "At least 8 characters", met: password.length >= 8 },
    { id: "upper", label: "One uppercase letter (A-Z)", met: /[A-Z]/.test(password) },
    { id: "lower", label: "One lowercase letter (a-z)", met: /[a-z]/.test(password) },
    { id: "number", label: "One number (0-9)", met: /\d/.test(password) },
    { id: "special", label: "One special character (!@#$...)", met: /[^A-Za-z0-9]/.test(password) },
  ];
}

export interface PasswordInputProps {
  id: string;
  label: string;
  value: string;
  onChange: (event: React.ChangeEvent<HTMLInputElement>) => void;
  placeholder?: string;
  autoComplete?: string;
  required?: boolean;
  showStrength?: boolean;
  error?: string;
  onBlur?: () => void;
}

export function PasswordInput({
  id,
  label,
  value,
  onChange,
  placeholder = "Enter password",
  autoComplete = "new-password",
  required = true,
  showStrength = false,
  error,
  onBlur,
}: PasswordInputProps) {
  const [visible, setVisible] = useState(false);

  const rules = useMemo(() => evaluatePasswordRules(value), [value]);
  const score = useMemo(() => rules.filter((rule) => rule.met).length, [rules]);

  const strengthLabel = useMemo(() => {
    if (!value) return "Enter a strong password";
    if (score <= 2) return "Weak";
    if (score <= 4) return "Fair";
    return "Strong";
  }, [value, score]);

  const strengthColor = useMemo(() => {
    if (!value) return "bg-slate-700";
    if (score <= 2) return "bg-rose-500";
    if (score <= 4) return "bg-amber-400";
    return "bg-emerald-400";
  }, [value, score]);

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-xs font-medium tracking-wide text-slate-300">
        {label}
        {required && <span className="ml-1 text-sky-400" aria-hidden="true">*</span>}
      </label>

      <div
        className={`group flex items-center gap-2.5 rounded-xl border bg-slate-900/80 px-3.5 py-2.5 transition-all duration-200 focus-within:ring-2 ${
          error
            ? "border-rose-500/70 focus-within:border-rose-400 focus-within:ring-rose-500/20"
            : "border-slate-700/80 hover:border-slate-600 focus-within:border-sky-400 focus-within:ring-sky-400/20"
        }`}
      >
        <LockKeyhole
          size={17}
          className="shrink-0 text-slate-400 transition-colors group-focus-within:text-sky-400"
        />
        <input
          id={id}
          type={visible ? "text" : "password"}
          value={value}
          onChange={onChange}
          onBlur={onBlur}
          placeholder={placeholder}
          autoComplete={autoComplete}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${id}-error` : undefined}
          className="w-full bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
        />
        <button
          type="button"
          onClick={() => setVisible((prev) => !prev)}
          aria-label={visible ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
          className="shrink-0 rounded-md p-1 text-slate-400 transition-colors hover:bg-slate-800 hover:text-sky-300 focus:outline-none"
        >
          {visible ? <EyeOff size={17} /> : <Eye size={17} />}
        </button>
      </div>

      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs font-medium text-rose-400">
          {error}
        </p>
      )}

      {showStrength && (
        <div className="mt-1 space-y-2 rounded-xl border border-slate-800/80 bg-slate-900/50 p-3">
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-400">Password strength</span>
            <span
              className={`font-semibold ${
                !value
                  ? "text-slate-500"
                  : score <= 2
                    ? "text-rose-400"
                    : score <= 4
                      ? "text-amber-300"
                      : "text-emerald-400"
              }`}
            >
              {strengthLabel}
            </span>
          </div>

          <div className="grid grid-cols-5 gap-1.5" aria-label={`Password strength ${score} of 5`}>
            {[1, 2, 3, 4, 5].map((level) => (
              <div
                key={level}
                className={`h-1.5 rounded-full transition-all duration-300 ${
                  score >= level ? strengthColor : "bg-slate-800"
                }`}
              />
            ))}
          </div>

          <ul className="grid grid-cols-1 gap-1 pt-1 sm:grid-cols-2">
            {rules.map((rule) => (
              <li
                key={rule.id}
                className={`flex items-center gap-1.5 text-[11px] transition-colors ${
                  rule.met ? "text-emerald-400" : "text-slate-400"
                }`}
              >
                {rule.met ? (
                  <Check size={13} className="shrink-0 text-emerald-400" />
                ) : (
                  <X size={13} className="shrink-0 text-slate-600" />
                )}
                <span>{rule.label}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
