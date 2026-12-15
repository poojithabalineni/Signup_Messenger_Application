import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ArrowRight, Eye, EyeOff, LockKeyhole, MessageCircle, ShieldCheck, Wifi } from "lucide-react";
import api from "../api";

function errorText(error) {
  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return detail.map((item) => item.msg).join(". ");
  return "Could not sign in. Check your connection and try again.";
}

export default function Login({ onLogin }) {
  const location = useLocation();
  const [form, setForm] = useState({ email_or_username: "", password: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [registered, setRegistered] = useState(Boolean(location.state?.registered));

  const submit = async (event) => {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const { data } = await api.post("/auth/login", form);
      onLogin(data);
    } catch (requestError) {
      setError(errorText(requestError));
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page">
      <div className="auth-shell">
        <aside className="auth-story">
          <div className="auth-brand"><span className="brand-symbol"><MessageCircle size={21} fill="currentColor" /></span><span>LAN Messenger</span></div>
          <div className="story-content">
            <span className="eyebrow"><i /> BUILT FOR YOUR CIRCLE</span>
            <h1>Good conversations<br /><em>stay close.</em></h1>
            <p>A calm, private space to keep your people in sync — right on your network.</p>
            <div className="story-points">
              <span><ShieldCheck size={17} /> Private network conversations</span>
              <span><Wifi size={17} /> Live messages, without the noise</span>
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
          <footer className="auth-story-footer"><span>Designed for your local network</span><span>01 — Private by design</span></footer>
        </aside>
        <section className="auth-content">
          <div className="auth-mobile-brand"><span className="brand-symbol"><MessageCircle size={19} fill="currentColor" /></span> LAN Messenger</div>
          <div className="auth-form-wrap">
            <div className="auth-heading">
              <span className="auth-kicker">WELCOME BACK</span>
              <h2>Sign in to your space</h2>
              <p>Your conversations are right where you left them.</p>
            </div>
            {registered && <div className="success-message"><ShieldCheck size={17} /> Account created. You can sign in now.<button type="button" onClick={() => setRegistered(false)} aria-label="Dismiss success message">×</button></div>}
            {error && <div className="form-error" role="alert">{error}</div>}
            <form className="auth-form" onSubmit={submit}>
              <label className="form-field">
                <span>Email or username</span>
                <div className="input-shell"><input autoComplete="username" value={form.email_or_username} onChange={(event) => setForm({ ...form, email_or_username: event.target.value })} placeholder="you or your username" required /></div>
              </label>
              <label className="form-field">
                <span>Password</span>
                <div className="input-shell"><LockKeyhole size={17} /><input type={showPassword ? "text" : "password"} autoComplete="current-password" value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} placeholder="Enter your password" required /><button type="button" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Hide password" : "Show password"}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div>
              </label>
              <button className="auth-submit" type="submit" disabled={loading}>
                {loading ? <><span className="spinner" /> Signing you in…</> : <>Continue <ArrowRight size={17} /></>}
              </button>
            </form>
            <div className="auth-switch">New to LAN Messenger? <Link to="/register">Create an account</Link></div>
            <div className="auth-secure-note"><ShieldCheck size={15} /> Your account stays on your private network.</div>
          </div>
          <footer className="auth-content-footer"><span>© LAN Messenger</span><span>Secure · Local · Yours</span></footer>
        </section>
      </div>
    </main>
  );
}
