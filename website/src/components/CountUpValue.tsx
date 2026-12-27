import { useEffect, useState } from "react";

interface CountUpValueProps {
  value: string;
}

/**
 * Smoothly animates leading decimal numbers while preserving units/prefixes
 * (e.g. "84.63%", "0.05 Hz", "<= 90 s", "4.95 ms"). Instant under reduced motion.
 */
export function CountUpValue({ value }: CountUpValueProps) {
  const match = value.match(/^([^0-9]*)([0-9]+(?:\.[0-9]+)?)(.*)$/);
  const [display, setDisplay] = useState(value);

  useEffect(() => {
    if (!match) {
      setDisplay(value);
      return;
    }
    const reduced =
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      document.documentElement.dataset.motion === "reduced";
    if (reduced) {
      setDisplay(value);
      return;
    }

    const prefix = match[1];
    const target = Number(match[2]);
    const suffix = match[3];
    const decimals = (match[2].split(".")[1] ?? "").length;
    const start = performance.now();
    const duration = 950;
    let rafId = 0;

    const tick = (now: number) => {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      const current = target * eased;
      setDisplay(`${prefix}${current.toFixed(decimals)}${suffix}`);
      if (p < 1) {
        rafId = requestAnimationFrame(tick);
      } else {
        setDisplay(value);
      }
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return <>{display}</>;
}
