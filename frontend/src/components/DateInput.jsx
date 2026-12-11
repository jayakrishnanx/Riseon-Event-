import React, { useRef } from "react";

export function DateInput({
  value,
  onChange,
  className = "input",
  placeholder = "dd-mm-yyyy",
  ...props
}) {
  const inputRef = useRef(null);
  const isEmpty = !value;

  const openPicker = () => {
    try {
      inputRef.current?.showPicker?.();
    } catch {
      // Native date input handles click/focus directly on iOS Safari
    }
  };

  return (
    <div className="date-input-wrap" onClick={openPicker}>
      <input
        ref={inputRef}
        type="date"
        value={value}
        onChange={onChange}
        className={`${className}${isEmpty ? " input-date-empty" : ""}`}
        {...props}
      />
      {isEmpty ? (
        <span className="date-placeholder" aria-hidden="true">
          <span>{placeholder}</span>
          <svg
            width="17"
            height="17"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <rect x="3" y="4" width="18" height="18" rx="2" ry="2" />
            <line x1="16" y1="2" x2="16" y2="6" />
            <line x1="8" y1="2" x2="8" y2="6" />
            <line x1="3" y1="10" x2="21" y2="10" />
          </svg>
        </span>
      ) : null}
    </div>
  );
}
