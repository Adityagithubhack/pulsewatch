"use client";

type BackButtonProps = {
  label?: string;
  onClick?: () => void;
  className?: string;
};

export function BackButton({ label = "Back", onClick, className = "" }: BackButtonProps) {
  function goBack() {
    if (onClick) {
      onClick();
      return;
    }
    try {
      if (document.referrer && new URL(document.referrer).origin === window.location.origin && window.history.length > 1) {
        window.history.back();
        return;
      }
    } catch {
      // Fall through to the dashboard home below.
    }
    window.location.assign("/");
  }

  return (
    <button type="button" className={`back-button ${className}`.trim()} onClick={goBack} aria-label="Go back">
      <span className="back-button-arrow" aria-hidden="true">←</span>
      <span>{label}</span>
    </button>
  );
}
