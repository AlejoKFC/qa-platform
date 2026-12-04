import { useEffect, useState } from "react";

const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Anima un número de 0 al valor final (respeta "reducir movimiento"). */
export function useCountUp(target: number | null, duration = 700): number | null {
  const [value, setValue] = useState<number | null>(target === null || prefersReducedMotion() ? target : 0);
  useEffect(() => {
    if (target === null || prefersReducedMotion()) {
      setValue(target);
      return;
    }
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / duration);
      setValue(Math.round(target * (1 - Math.pow(1 - t, 3)) * 10) / 10);
      if (t < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);
  return value;
}

export function CountUp({ value, suffix = "" }: { value: number | null; suffix?: string }) {
  const shown = useCountUp(value);
  return <>{shown === null ? "—" : `${Number.isInteger(shown) ? shown : shown.toFixed(1)}${suffix}`}</>;
}

export function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return debounced;
}

export const scoreClass = (score: number) => (score >= 80 ? "good" : score >= 60 ? "warn" : "bad");

export const formatDate = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });

/** For dense lists: "Nov 30, 10:00 PM" this year, "Nov 30, 2025" for older cases. */
export const formatShort = (iso: string) => {
  const date = new Date(iso);
  return date.getFullYear() === new Date().getFullYear()
    ? date.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
    : date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
};

export const CHANNEL_LABEL = { chat: "Chat", ticket: "Ticket" } as const;

export const STATUS_LABEL = {
  pending: "To review",
  on_hold: "Kept in review",
  approved: "Approved",
  corrected: "Corrected",
} as const;

export const prettify = (id: string) => id.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
