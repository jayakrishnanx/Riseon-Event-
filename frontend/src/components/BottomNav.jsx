import React, { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";

const NON_KEYBOARD_INPUT_TYPES = new Set([
  "button",
  "submit",
  "reset",
  "checkbox",
  "radio",
  "file",
  "range",
  "color",
]);

function isEditableElement(el) {
  if (!el || !el.tagName) return false;
  const tag = el.tagName.toUpperCase();
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") {
    const type = (el.type || "text").toLowerCase();
    return !NON_KEYBOARD_INPUT_TYPES.has(type);
  }
  return Boolean(el.isContentEditable);
}

export function BottomNav() {
  const location = useLocation();
  const [hideForKeyboard, setHideForKeyboard] = useState(false);

  const isBookingsActive =
    location.pathname === "/bookings" ||
    (location.pathname.startsWith("/bookings/") &&
      location.pathname !== "/bookings/new");

  useEffect(() => {
    let blurTimer = null;
    let settleTimer = null;
    const isMobileViewport = () =>
      window.matchMedia("(max-width: 768px)").matches ||
      window.matchMedia("(pointer: coarse)").matches;

    const resetViewportVars = () => {
      const rootStyle = document.documentElement.style;
      rootStyle.removeProperty("--vv-top");
      rootStyle.removeProperty("--vv-bottom");
      rootStyle.removeProperty("--vv-height");
      if (window.scrollY !== 0 || window.scrollX !== 0) {
        window.scrollTo(0, 0);
      }
    };

    const updateKeyboardState = () => {
      const vv = window.visualViewport;
      const viewportShrunk =
        Boolean(vv) && window.innerHeight - vv.height > 130;
      const mobileInputActive =
        isMobileViewport() && isEditableElement(document.activeElement);

      if (viewportShrunk && mobileInputActive && vv) {
        const rootStyle = document.documentElement.style;
        rootStyle.setProperty("--vv-top", `${Math.max(0, vv.offsetTop)}px`);
        rootStyle.setProperty("--vv-bottom", "auto");
        rootStyle.setProperty("--vv-height", `${vv.height}px`);
      } else {
        resetViewportVars();
      }
      setHideForKeyboard(viewportShrunk || mobileInputActive);
    };

    const handleWindowScroll = () => {
      const vv = window.visualViewport;
      const viewportShrunk =
        Boolean(vv) && window.innerHeight - vv.height > 130;
      if (!viewportShrunk && (window.scrollY !== 0 || window.scrollX !== 0)) {
        window.scrollTo(0, 0);
      }
    };

    const handleFocusIn = () => {
      if (blurTimer) {
        clearTimeout(blurTimer);
        blurTimer = null;
      }
      if (settleTimer) {
        clearTimeout(settleTimer);
        settleTimer = null;
      }
      updateKeyboardState();
    };

    const handleFocusOut = () => {
      if (blurTimer) clearTimeout(blurTimer);
      if (settleTimer) clearTimeout(settleTimer);
      blurTimer = setTimeout(updateKeyboardState, 110);
      settleTimer = setTimeout(updateKeyboardState, 350);
    };

    document.addEventListener("focusin", handleFocusIn);
    document.addEventListener("focusout", handleFocusOut);
    window.addEventListener("scroll", handleWindowScroll, { passive: true });
    window.visualViewport?.addEventListener("resize", updateKeyboardState);
    window.visualViewport?.addEventListener("scroll", updateKeyboardState);

    return () => {
      if (blurTimer) clearTimeout(blurTimer);
      if (settleTimer) clearTimeout(settleTimer);
      resetViewportVars();
      document.removeEventListener("focusin", handleFocusIn);
      document.removeEventListener("focusout", handleFocusOut);
      window.removeEventListener("scroll", handleWindowScroll);
      window.visualViewport?.removeEventListener("resize", updateKeyboardState);
      window.visualViewport?.removeEventListener("scroll", updateKeyboardState);
    };
  }, []);

  if (hideForKeyboard) return null;

  return (
    <nav className="bottom-nav" aria-label="Main navigation">
      <NavLink
        to="/dashboard"
        className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
      >
        {({ isActive }) => (
          <>
            {isActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z" />
            </svg>
            <span>Home</span>
          </>
        )}
      </NavLink>

      <NavLink
        to="/bookings"
        className={() => `nav-item ${isBookingsActive ? "active" : ""}`}
      >
        {() => (
          <>
            {isBookingsActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
              <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
            </svg>
            <span>Bookings</span>
          </>
        )}
      </NavLink>

      <NavLink
        to="/calendar"
        className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
      >
        {({ isActive }) => (
          <>
            {isActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="4" width="18" height="18" rx="3" />
              <line x1="16" y1="2" x2="16" y2="6" />
              <line x1="8" y1="2" x2="8" y2="6" />
              <line x1="3" y1="10" x2="21" y2="10" />
            </svg>
            <span>Calendar</span>
          </>
        )}
      </NavLink>

      <NavLink
        to="/quotations"
        className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
      >
        {({ isActive }) => (
          <>
            {isActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
              <line x1="8" y1="13" x2="16" y2="13" />
              <line x1="8" y1="17" x2="13" y2="17" />
            </svg>
            <span>Quotes</span>
          </>
        )}
      </NavLink>

      <NavLink
        to="/bookings/new"
        className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
      >
        {({ isActive }) => (
          <>
            {isActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="12" r="9" />
              <line x1="12" y1="8" x2="12" y2="16" />
              <line x1="8" y1="12" x2="16" y2="12" />
            </svg>
            <span>Add</span>
          </>
        )}
      </NavLink>

      <NavLink
        to="/settings"
        className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
      >
        {({ isActive }) => (
          <>
            {isActive ? <span className="nav-active-pip" /> : null}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="12" cy="8" r="4" />
              <path d="M5 20a7 7 0 0 1 14 0" />
            </svg>
            <span>Settings</span>
          </>
        )}
      </NavLink>
    </nav>
  );
}
