import React from "react";
import { createRoot } from "react-dom/client";
import "@fontsource/plus-jakarta-sans/400.css";
import "@fontsource/plus-jakarta-sans/500.css";
import "@fontsource/plus-jakarta-sans/600.css";
import "@fontsource/plus-jakarta-sans/700.css";
import "@fontsource/plus-jakarta-sans/800.css";
import { registerSW } from "virtual:pwa-register";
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
}

registerSW({
  immediate: true,
  onRegisteredSW(swUrl, registration) {
    if (!registration) return;
    let lastCheckAt = Date.now();
    const checkForUpdate = async () => {
      if (registration.installing) return;
      if ("connection" in navigator && !navigator.onLine) return;
      try {
        const res = await fetch(swUrl, {
          cache: "no-store",
          headers: {
            cache: "no-store",
            "cache-control": "no-cache",
          },
        });
        if (res.status === 200) {
          await registration.update();
        }
      } catch {
        // ignore transient network check failures
      }
    };

    void checkForUpdate();

    setInterval(() => {
      lastCheckAt = Date.now();
      void checkForUpdate();
    }, 60 * 1000);

    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        if (Date.now() - lastCheckAt >= 20 * 1000) {
          lastCheckAt = Date.now();
          void checkForUpdate();
        }
      }
    });
  },
});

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
