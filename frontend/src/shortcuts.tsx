import { useEffect, useRef } from "react";

/** Shortcuts never fire while the analyst is typing (search, scores, note) or holding a modifier. */
export function isTyping(event: KeyboardEvent): boolean {
  if (event.ctrlKey || event.metaKey || event.altKey) return true;
  const target = event.target as HTMLElement | null;
  if (!target) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

/** Ctrl+Enter (⌘+Enter on a Mac): the usual "send" gesture, so it is hard to press by accident. */
export const isSubmitKey = (event: KeyboardEvent) => event.key === "Enter" && (event.ctrlKey || event.metaKey);

const SHORTCUTS: [string[], string][] = [
  [["J"], "Next case"],
  [["K"], "Previous case"],
  [["Ctrl", "Enter"], "Approve, or save your correction"],
  [["H"], "Keep in review (opens the note)"],
  [["1"], "Conversation (on narrow screens)"],
  [["2"], "AI analysis (on narrow screens)"],
  [["/"], "Filter by agent"],
  [["?"], "Show or hide this list"],
];

export function ShortcutsHelp({ onClose }: { onClose: () => void }) {
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => closeRef.current?.focus(), []);
  return (
    <div className="overlay" onMouseDown={onClose}>
      <div
        className="shortcuts-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="shortcuts-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="dialog-head">
          <h2 id="shortcuts-title">Keyboard shortcuts</h2>
          <button ref={closeRef} type="button" className="icon-button" aria-label="Close" onClick={onClose}>×</button>
        </div>
        <dl className="shortcut-list">
          {SHORTCUTS.map(([keys, label]) => (
            <div key={label}>
              <dt>{keys.map((key, i) => <span key={key}>{i > 0 && " + "}<kbd>{key}</kbd></span>)}</dt>
              <dd>{label}</dd>
            </div>
          ))}
        </dl>
        <p className="meta">Shortcuts are off while you type in a field. Ctrl+Enter also works from the score boxes and the note.</p>
      </div>
    </div>
  );
}
