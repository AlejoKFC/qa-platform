import { useEffect, useState } from "react";

/** Seconds until the JWT expires (null if it cannot be read). The signature is checked by the server. */
export function secondsLeft(token: string): number | null {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const { exp } = JSON.parse(atob(payload)) as { exp?: number };
    return typeof exp === "number" ? Math.floor(exp - Date.now() / 1000) : null;
  } catch {
    return null;
  }
}

/** Re-renders every 15 s with the seconds left in the session. */
export function useSecondsLeft(token: string): number | null {
  const [left, setLeft] = useState(() => secondsLeft(token));
  useEffect(() => {
    setLeft(secondsLeft(token));
    const timer = window.setInterval(() => setLeft(secondsLeft(token)), 15_000);
    return () => window.clearInterval(timer);
  }, [token]);
  return left;
}

/** A correction in progress survives a session renewal, a reload or a sign-in again. */
const DRAFT_PREFIX = "qa_review_draft:";
export type ReviewDraft = { values: Record<string, string>; note: string };

export function loadDraft(interactionId: number): ReviewDraft | null {
  try {
    const raw = sessionStorage.getItem(DRAFT_PREFIX + interactionId);
    return raw ? (JSON.parse(raw) as ReviewDraft) : null;
  } catch {
    return null;
  }
}

export function saveDraft(interactionId: number, draft: ReviewDraft): void {
  try {
    sessionStorage.setItem(DRAFT_PREFIX + interactionId, JSON.stringify(draft));
  } catch {
    /* storage unavailable: the draft only lives in memory */
  }
}

export function clearDraft(interactionId: number): void {
  try {
    sessionStorage.removeItem(DRAFT_PREFIX + interactionId);
  } catch {
    /* nothing to clear */
  }
}

/** Signing out on purpose discards every draft, so the next person on this tab never sees them.
 * An expired session keeps them: that is the case drafts exist for. */
export function clearAllDrafts(): void {
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (key.startsWith(DRAFT_PREFIX)) sessionStorage.removeItem(key);
    }
  } catch {
    /* nothing to clear */
  }
}
