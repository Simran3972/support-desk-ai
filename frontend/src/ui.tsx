import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./api";

export const money = (n: number) => "₹" + n.toLocaleString("en-IN", { minimumFractionDigits: 2 });
export const when = (s: string) => new Date(s).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

export function Badge({ value }: { value: string }) {
  return <span className={`badge b-${value}`}>{value.replace("_", " ")}</span>;
}
export const Spinner = () => <p className="muted" role="status">Loading…</p>;
export const Empty = ({ text }: { text: string }) => <p className="empty">{text}</p>;
export const ErrorBox = ({ error }: { error: string | null }) => (error ? <p className="error" role="alert">{error}</p> : null);

export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(() => {
    setLoading(true);
    fn().then((d) => { setData(d); setError(null); })
      .catch((e: ApiError) => setError(e.message))
      .finally(() => setLoading(false));
  }, deps);
  useEffect(run, [run]);
  return { data, error, loading, reload: run };
}

export function fieldError(e: unknown, field: string): string | undefined {
  return e instanceof ApiError ? e.details.find((d) => d.field === field)?.message : undefined;
}
