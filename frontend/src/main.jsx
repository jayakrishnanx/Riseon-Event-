import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/plus-jakarta-sans/400.css";
import "@fontsource/plus-jakarta-sans/500.css";
import "@fontsource/plus-jakarta-sans/600.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "@fontsource/plus-jakarta-sans/800.css";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/inter/800.css";
import App from "./App";
import "./styles/app.css";

try {
  localStorage.removeItem("riseon_theme_v1");
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-accent");
  const metaTheme = document.querySelector('meta[name="theme-color"]');
  if (metaTheme) metaTheme.setAttribute("content", "#F7F8FC");
} catch {
  // ignore
}

if ("serviceWorker" in navigator) {
  let hadController = Boolean(navigator.serviceWorker.controller);
  let refreshing = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (!hadController) {
      hadController = true;
      return;
    }
    if (refreshing) return;
    refreshing = true;
    window.location.reload();
  });

  window.addEventListener("load", () => {
    navigator.serviceWorker
      .register("/sw.js", { updateViaCache: "none" })
      .then((registration) => {
        let lastCheckAt = Date.now();
        const checkForUpdate = () => {
          if ("connection" in navigator && !navigator.onLine) return;
          void registration.update().catch(() => {});
        };

        checkForUpdate();
        setInterval(() => {
          lastCheckAt = Date.now();
          checkForUpdate();
        }, 60 * 1000);

        document.addEventListener("visibilitychange", () => {
          if (
            document.visibilityState === "visible" &&
            Date.now() - lastCheckAt >= 15 * 1000
          ) {
            lastCheckAt = Date.now();
            checkForUpdate();
          }
        });
      })
      .catch(() => {});
  });
}

class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  handleRecover = async () => {
    try {
      if ("serviceWorker" in navigator) {
        const regs = await navigator.serviceWorker.getRegistrations();
        await Promise.all(regs.map((r) => r.unregister()));
      }
      if ("caches" in window) {
        const names = await caches.keys();
        await Promise.all(names.map((n) => caches.delete(n)));
      }
    } catch {
      // ignore cleanup errors
    }
    window.location.reload();
  };

  render() {
    if (this.state.error) {
      return (
        <div className="login-wrap" style={{ textAlign: "center" }}>
          <div className="card" style={{ padding: 24 }}>
            <h2 style={{ margin: "0 0 8px", fontSize: 20 }}>
              Something went wrong
            </h2>
            <p className="muted-text" style={{ margin: "0 0 16px" }}>
              {this.state.error?.message || "A display error occurred."}
            </p>
            <button
              type="button"
              className="btn btn-primary"
              onClick={this.handleRecover}
            >
              Reload App
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

window.addEventListener("vite:preloadError", () => {
  window.location.reload();
});

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <AppErrorBoundary>
      <App />
    </AppErrorBoundary>
  </React.StrictMode>
);

if (typeof window.__riseonBootMounted === "function") {
  window.__riseonBootMounted();
}
