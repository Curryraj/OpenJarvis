import { useRef, useState } from 'react';
import type { SpeechState } from '../../hooks/useSpeech';

interface MicButtonProps {
  state: SpeechState;
  /** Click / keyboard activation — toggles recording. */
  onClick: () => void;
  /** Press-and-hold started (push-to-talk). */
  onHoldStart?: () => void;
  /** Hold released normally — send what was recorded. */
  onHoldEnd?: () => void;
  /** Pointer left the button or the gesture was interrupted — discard. */
  onHoldCancel?: () => void;
  disabled?: boolean;
  reason?: 'not-enabled' | 'no-backend' | 'streaming';
}

export function MicButton({
  state,
  onClick,
  onHoldStart,
  onHoldEnd,
  onHoldCancel,
  disabled,
  reason,
}: MicButtonProps) {
  const [showTooltip, setShowTooltip] = useState(false);
  // Distinguishes "this recording came from a hold" from a click-toggle, so
  // releasing the pointer only ends a recording the hold itself began.
  const holdingRef = useRef(false);

  const tooltipText =
    reason === 'not-enabled'
      ? 'Enable in Settings'
      : reason === 'no-backend'
        ? 'Speech backend not configured'
        : reason === 'streaming'
          ? 'Wait for response'
          : state === 'recording'
            ? 'Release to send · click to stop'
            : state === 'transcribing'
              ? 'Transcribing...'
              : 'Hold to talk · click to toggle';

  const isInactive = disabled || state === 'transcribing';

  const holdSupported = Boolean(onHoldStart && onHoldEnd);

  const handlePointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    // Primary button / touch / pen only, and never while unusable.
    if (!holdSupported || isInactive || e.button !== 0) return;
    holdingRef.current = true;
    // Keep receiving pointerup even if the finger drifts off the button.
    e.currentTarget.setPointerCapture?.(e.pointerId);
    onHoldStart?.();
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (!holdingRef.current) return;
    holdingRef.current = false;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
    onHoldEnd?.();
  };

  const handlePointerCancel = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (!holdingRef.current) return;
    holdingRef.current = false;
    e.currentTarget.releasePointerCapture?.(e.pointerId);
    onHoldCancel?.();
  };

  const handleClick = () => {
    // A hold already handled this gesture; the trailing click is a duplicate.
    // Keyboard activation still reaches here, so the button stays operable
    // without a pointer.
    if (holdingRef.current) return;
    onClick();
  };

  return (
    <div
      className="relative"
      onMouseEnter={() => setShowTooltip(true)}
      onMouseLeave={() => setShowTooltip(false)}
    >
      <button
        onClick={handleClick}
        onPointerDown={handlePointerDown}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerCancel}
        onLostPointerCapture={handlePointerCancel}
        // Stop touch-and-hold from selecting text or firing the context menu.
        onContextMenu={(e) => holdingRef.current && e.preventDefault()}
        aria-label={tooltipText}
        disabled={isInactive}
        className="p-2 rounded-xl transition-all shrink-0"
        style={{
          // Suppress the browser's own touch gestures so a hold records
          // instead of scrolling or selecting.
          touchAction: 'none',
          background: state === 'recording'
            ? 'var(--color-error)'
            : 'transparent',
          color: state === 'recording'
            ? 'white'
            : isInactive
              ? 'var(--color-text-tertiary)'
              : 'var(--color-text-secondary)',
          cursor: isInactive ? 'default' : 'pointer',
          opacity: isInactive ? 0.35 : 1,
          animation: state === 'recording' ? 'pulse 1.5s ease-in-out infinite' : 'none',
        }}
      >
        {state === 'transcribing' ? (
          <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
            <circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" strokeWidth="2" strokeDasharray="28" strokeDashoffset="10">
              <animateTransform attributeName="transform" type="rotate" from="0 8 8" to="360 8 8" dur="1s" repeatCount="indefinite" />
            </circle>
          </svg>
        ) : (
          <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor">
            <path d="M5 3a3 3 0 0 1 6 0v5a3 3 0 0 1-6 0V3z" />
            <path d="M3.5 6.5A.5.5 0 0 1 4 7v1a4 4 0 0 0 8 0V7a.5.5 0 0 1 1 0v1a5 5 0 0 1-4.5 4.975V15h3a.5.5 0 0 1 0 1h-7a.5.5 0 0 1 0-1h3v-2.025A5 5 0 0 1 3 8V7a.5.5 0 0 1 .5-.5z" />
          </svg>
        )}
      </button>
      {showTooltip && isInactive && (
        <div
          className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 px-2.5 py-1.5 rounded-lg text-xs whitespace-nowrap pointer-events-none"
          style={{
            background: 'var(--color-text)',
            color: 'var(--color-bg)',
            boxShadow: '0 2px 8px rgba(0,0,0,0.15)',
          }}
        >
          {tooltipText}
        </div>
      )}
    </div>
  );
}
