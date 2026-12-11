import React, { useState } from "react";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { signIn } = useAuth();
  const [username, setUsername] = useState("owner");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!username.trim()) {
      setError("Please enter your username.");
      return;
    }
    if (!password) {
      setError("Please enter your password.");
      return;
    }
    setSubmitting(true);
    try {
      await signIn(username, password);
    } catch (err) {
      setError(err.message || "Invalid username or password.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-wrap">
      <div className="brand-header">
        <div className="brand-logo-badge">
          <img
            src="/icons/icon-192.png"
            alt="Riseon Logo"
            style={{ width: 52, height: 52, objectFit: "contain" }}
          />
        </div>
        <h1 className="brand-title">Riseon Event Planners</h1>
        <p className="brand-sub">Owner Booking Diary • Sign in to continue</p>
      </div>

      <form className="card" style={{ padding: 22 }} onSubmit={handleSubmit}>
        <h2 style={{ margin: "0 0 16px", fontSize: 21, fontWeight: 800 }}>
          Welcome Back
        </h2>

        {error ? <div className="alert-error">{error}</div> : null}

        <div className="field">
          <label className="field-label" htmlFor="login-user">
            Username
          </label>
          <input
            id="login-user"
            className="input"
            type="text"
            autoCapitalize="none"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="owner"
          />
        </div>

        <div className="field">
          <label className="field-label" htmlFor="login-pass">
            Password
          </label>
          <input
            id="login-pass"
            className="input"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Enter password"
          />
        </div>

        <button className="btn btn-primary" type="submit" disabled={submitting}>
          {submitting ? "Signing in..." : "Sign In"}
        </button>
      </form>
    </div>
  );
}
