import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Eye, EyeOff, LockKeyhole, MessageCircle, ShieldCheck, UserRound } from "lucide-react";
import api from "../api";

function errorText(error) {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join(". ");
  return "Could not create your account. Please try again.";
}

export default function Register() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ full_name: "", username: "", email: "", password: "", confirm_password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const strength = useMemo(() => {
    const password = form.password;
    return [password.length >= 8, /[A-Z]/.test(password), /[a-z]/.test(password), /\d/.test(password), /[^A-Za-z0-9]/.test(password)].filter(Boolean).length;
  }, [form.password]);

  const update = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));
  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (form.password !== form.confirm_password) {
      setError("Your passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      await api.post("/auth/register", form);
      navigate("/login", { state: { registered: true } });
    } catch (requestError) {
      setError(errorText(requestError));
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-shell register-shell">
        <aside className="auth-story">
          <div className="auth-brand"><img src="/ocnora-connect-icon.svg" alt="Ocnora Connect" width="28" height="28" style={{ borderRadius: 8 }} /><span>Ocnora Connect</span></div>
          <div className="story-content">
            <span className="eyebrow"><i /> A LITTLE CLOSER, EVERY DAY</span>
            <h1>Your people.<br /><em>Your place.</em></h1>
            <p>Create your account and start a thoughtful conversation with anyone on your network.</p>
            <div className="story-points">
              <span><ShieldCheck size={17} /> Built around your privacy</span>
              <span><UserRound size={17} /> Your profile, your identity</span>
            </div>
            <div className="story-art" aria-hidden="true">
              <div className="art-glow" />
              <span className="story-orbit story-orbit-a" />
              <span className="story-orbit story-orbit-b" />
              <span className="story-orbit story-orbit-c" />
              <div className="story-bubble"><MessageCircle size={32} /></div>
              <span className="story-node node-a" />
              <span className="story-node node-b" />
              <span className="story-node node-c" />
            </div>
          </div>
          <footer className="auth-story-footer"><span>Designed for your local network</span><span>02 — Make it yours</span></footer>
        </aside>
        <section className="auth-content">
          <div className="auth-mobile-brand"><img src="/ocnora-connect-icon.svg" alt="Ocnora Connect" width="24" height="24" style={{ borderRadius: 6 }} /> Ocnora Connect</div>
          <div className="auth-form-wrap register-form-wrap">
            <Link className="back-link" to="/login"><ArrowLeft size={15} /> Back to sign in</Link>
            <div className="auth-heading">
              <span className="auth-kicker">GET STARTED</span>
              <h2>Create your account</h2>
              <p>It only takes a moment to make your space.</p>
            </div>
            {error && <div className="form-error" role="alert">{error}</div>}
            <form className="auth-form" onSubmit={submit}>
              <label className="form-field"><span>Full name</span><div className="input-shell"><UserRound size={17} /><input autoComplete="name" value={form.full_name} onChange={update("full_name")} minLength={2} maxLength={100} placeholder="How should we call you?" required /></div></label>
              <label className="form-field"><span>Username</span><div className="input-shell"><span className="input-prefix">@</span><input autoComplete="username" value={form.username} onChange={update("username")} minLength={3} maxLength={30} pattern="[A-Za-z0-9_.-]+" placeholder="Choose a username" required /></div><small>3–30 letters, numbers, dots, dashes or underscores.</small></label>
              <label className="form-field"><span>Email address</span><div className="input-shell"><input type="email" autoComplete="email" value={form.email} onChange={update("email")} placeholder="you@example.com" required /></div></label>
              <label className="form-field"><span>Password</span><div className="input-shell"><LockKeyhole size={17} /><input type={showPassword ? "text" : "password"} autoComplete="new-password" value={form.password} onChange={update("password")} minLength={8} maxLength={128} placeholder="At least 8 characters" required /><button type="button" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Hide password" : "Show password"}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div>
                <span className="strength-meter" aria-label={`Password strength ${strength} of 5`}>{[1, 2, 3, 4, 5].map((level) => <i key={level} className={strength >= level ? `filled strength-${strength}` : ""} />)}<small>{form.password ? strength < 3 ? "Add variety to strengthen your password" : strength < 5 ? "Good start" : "Strong password" : "Use 8+ characters"}</small></span>
              </label>
              <label className="form-field"><span>Confirm password</span><div className="input-shell"><input type={showConfirm ? "text" : "password"} autoComplete="new-password" value={form.confirm_password} onChange={update("confirm_password")} placeholder="Type it once more" required /><button type="button" onClick={() => setShowConfirm((value) => !value)} aria-label={showConfirm ? "Hide confirmation" : "Show confirmation"}>{showConfirm ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></label>
              <button className="auth-submit" type="submit" disabled={loading}>
                {loading ? <><span className="spinner" /> Creating your account…</> : <>Create account <ArrowRight size={17} /></>}
              </button>
            </form>
            <div className="auth-switch">Already have an account? <Link to="/login">Sign in</Link></div>
          </div>
          <footer className="auth-content-footer"><span>© Ocnora Connect · Ocnora</span><span>One Platform. Every Connection.</span></footer>
        </section>
      </div>
    </main>
  );
}
