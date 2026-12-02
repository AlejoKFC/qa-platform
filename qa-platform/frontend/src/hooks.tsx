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
  new Date(iso).toLocaleString("es-CO", { dateStyle: "medium", timeStyle: "short" });

export const CHANNEL_LABEL = { chat: "Chat", ticket: "Ticket" } as const;
