import React from "react";
import { ShieldQuestion } from "lucide-react";
import { FormInput } from "./FormInput";

export const SECURITY_QUESTIONS = [
  "What was the name of your first pet?",
  "What is your childhood nickname?",
  "What was the name of your first school?",
  "What is your favourite childhood memory?",
] as const;

export interface SecurityQuestionProps {
  question: string;
  answer: string;
  onQuestionChange: (value: string) => void;
  onAnswerChange: (event: React.ChangeEvent<HTMLInputElement>) => void;
  onAnswerBlur?: () => void;
  questionError?: string;
  answerError?: string;
}

export function SecurityQuestion({
  question,
  answer,
  onQuestionChange,
  onAnswerChange,
  onAnswerBlur,
  questionError,
  answerError,
}: SecurityQuestionProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-1.5">
        <label htmlFor="securityQuestion" className="text-xs font-medium tracking-wide text-slate-300">
          Security Question
          <span className="ml-1 text-sky-400" aria-hidden="true">*</span>
        </label>

        <div
          className={`group flex items-center gap-2.5 rounded-xl border bg-slate-900/80 px-3.5 py-2.5 transition-all duration-200 focus-within:ring-2 ${
            questionError
              ? "border-rose-500/70 focus-within:border-rose-400 focus-within:ring-rose-500/20"
              : "border-slate-700/80 hover:border-slate-600 focus-within:border-sky-400 focus-within:ring-sky-400/20"
          }`}
        >
          <ShieldQuestion
            size={17}
            className="shrink-0 text-slate-400 transition-colors group-focus-within:text-sky-400"
          />
          <select
            id="securityQuestion"
            value={question}
            onChange={(e) => onQuestionChange(e.target.value)}
            required
            aria-invalid={Boolean(questionError)}
            className="w-full bg-transparent text-sm text-slate-100 focus:outline-none"
          >
            <option value="" className="bg-slate-900 text-slate-400">
              Select a security question
            </option>
            {SECURITY_QUESTIONS.map((q) => (
              <option key={q} value={q} className="bg-slate-900 text-slate-100">
                {q}
              </option>
            ))}
          </select>
        </div>

        {questionError && (
          <p role="alert" className="text-xs font-medium text-rose-400">
            {questionError}
          </p>
        )}
      </div>

      <FormInput
        id="securityAnswer"
        label="Security Answer"
        type="text"
        placeholder="Enter your answer"
        value={answer}
        onChange={onAnswerChange}
        onBlur={onAnswerBlur}
        error={answerError}
        helperText="Used for account recovery. Stored securely on the server."
        required
      />
    </div>
  );
}
