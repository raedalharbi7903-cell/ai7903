import { useEffect, useRef, useState } from "react";
import { ApiClientError, requestJson } from "./http";

const messages = {
  unavailable: "تعذّر تحميل البيانات.",
  invalidResponse: "استجابة غير صالحة.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق.",
    403: "يتطلب العرض جلسة المؤسس مع التحقق متعدد العوامل.",
  },
};

export function useFounderRead<T>(path: string, parse: (value: unknown) => T) {
  const active = useRef<AbortController | null>(null);
  const [data, setData] = useState<T | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function load() {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setData(null);
    setError(null);
    setBusy(true);
    try {
      const result = await requestJson(
        path,
        { method: "GET", signal: controller.signal },
        parse,
        messages,
      );
      if (!controller.signal.aborted) setData(result);
    } catch (reason) {
      if (!controller.signal.aborted)
        setError(
          reason instanceof ApiClientError ? reason.message : messages.unavailable,
        );
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return { data, busy, error, load };
}
