import React from "react";

export interface FormInputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "prefix"> {
  id: string;
  label: string;
  icon?: React.ReactNode;
  prefix?: string;
  error?: string;
  helperText?: string;
}

export function FormInput({
  id,
  label,
  icon,
  prefix,
  error,
  helperText,
  className = "",
  required,
  ...rest
}: FormInputProps) {
  const describedBy = [
    error ? `${id}-error` : null,
    helperText ? `${id}-helper` : null,
  ]
    .filter(Boolean)
    .join(" ");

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
        {icon && (
          <span className="shrink-0 text-slate-400 transition-colors group-focus-within:text-sky-400">
            {icon}
          </span>
        )}
        {prefix && (
          <span className="shrink-0 select-none text-sm font-semibold text-sky-400/90">
            {prefix}
          </span>
        )}
        <input
          id={id}
          required={required}
          aria-invalid={Boolean(error)}
          aria-describedby={describedBy || undefined}
          className={`w-full bg-transparent text-sm text-slate-100 placeholder-slate-500 focus:outline-none ${className}`}
          {...rest}
        />
      </div>

      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs font-medium text-rose-400">
          {error}
        </p>
      )}
      {helperText && (
        <p id={`${id}-helper`} className="text-xs leading-relaxed text-slate-400">
          {helperText}
        </p>
      )}
    </div>
  );
}
