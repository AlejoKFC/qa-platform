import { useEffect } from "react";

/**
 * Measures how long a case is really being reviewed: only while it is open, the tab is visible
 * and the analyst is not idle. The total per case survives navigation and page reloads
 * (sessionStorage) and is sent with the decision. The server never accepts more than the
 * wall-clock time since the case was first opened.
 */

const STORAGE_KEY = "qa_review_active_seconds";
const IDLE_AFTER_MS = 2 * 60 * 1000; // no mouse/keyboard for 2 minutes = not reviewing
const TICK_MS = 1000;

let lastActivity = Date.now();
let listening = false;
let memory: Record<string, number> = {};

function load(): Record<string, number> {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) memory = JSON.parse(raw) as Record<string, number>;
  } catch {
    /* storage unavailable: keep counting in memory */
  }
  return memory;
}

function save(): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(memory));
  } catch {
    /* storage unavailable: keep counting in memory */
  }
}

function listenForActivity(): void {
  if (listening) return;
  listening = true;
  const touch = () => {
    lastActivity = Date.now();
  };
  for (const event of ["pointerdown", "pointermove", "keydown", "wheel", "scroll", "touchstart"]) {
    window.addEventListener(event, touch, { passive: true, capture: true });
  }
}

export function activeSeconds(interactionId: number): number {
  return Math.round(load()[interactionId] ?? 0);
}

export function clearActiveSeconds(interactionId: number): void {
  load();
  delete memory[interactionId];
  save();
}

/** Counts active seconds for `interactionId` while `running` is true. */
export function useActiveReviewTimer(interactionId: number | null, running: boolean): void {
  useEffect(() => {
    if (interactionId === null || !running) return;
    listenForActivity();
    lastActivity = Date.now(); // opening the case is activity
    load();
    const timer = window.setInterval(() => {
      const visible = document.visibilityState === "visible";
      const idle = Date.now() - lastActivity > IDLE_AFTER_MS;
      if (!visible || idle) return;
      memory[interactionId] = (memory[interactionId] ?? 0) + TICK_MS / 1000;
      save();
    }, TICK_MS);
    return () => window.clearInterval(timer);
  }, [interactionId, running]);
}
