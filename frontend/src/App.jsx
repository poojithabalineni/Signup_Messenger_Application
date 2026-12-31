import { useCallback, useState } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import api from "./api";
import Login from "./pages/Login";
import SignupPage from "./pages/SignupPage";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import AccountRecoveryPage from "./pages/AccountRecoveryPage";
import Messenger from "./pages/Messenger";
import { CallProvider } from "./context/CallContext";
import { ThemeProvider } from "./context/ThemeContext";

export default function App() {
  const [user, setUser] = useState(() => {
    const saved = localStorage.getItem("lan_user");
    return saved ? JSON.parse(saved) : null;
  });
  const navigate = useNavigate();

  const login = (payload) => {
    localStorage.setItem("lan_access_token", payload.access_token);
    localStorage.setItem("lan_refresh_token", payload.refresh_token);
    localStorage.setItem("lan_user", JSON.stringify(payload.user));
    setUser(payload.user);
  };

  const updateUser = useCallback((updatedUser) => {
    localStorage.setItem("lan_user", JSON.stringify(updatedUser));
    setUser(updatedUser);
  }, []);

  const logout = async () => {
    try {
      await api.post("/auth/logout", { refresh_token: localStorage.getItem("lan_refresh_token") });
    } catch {}
    ["lan_access_token", "lan_refresh_token", "lan_user"].forEach((key) => localStorage.removeItem(key));
    setUser(null);
    navigate("/login");
  };

  return (
    <ThemeProvider>
      <CallProvider user={user}>
        <Routes>
          <Route path="/login" element={user ? <Navigate to="/" /> : <Login onLogin={login} />} />
          <Route path="/register" element={user ? <Navigate to="/" /> : <SignupPage onLogin={login} />} />
          <Route path="/signup" element={user ? <Navigate to="/" /> : <SignupPage onLogin={login} />} />
          <Route path="/forgot-password" element={user ? <Navigate to="/" /> : <ForgotPasswordPage />} />
          <Route path="/account-recovery" element={user ? <Navigate to="/" /> : <AccountRecoveryPage />} />
          <Route path="/" element={user ? <Messenger user={user} onLogout={logout} onUserUpdate={updateUser} /> : <Navigate to="/login" />} />
        </Routes>
      </CallProvider>
    </ThemeProvider>
  );
}
