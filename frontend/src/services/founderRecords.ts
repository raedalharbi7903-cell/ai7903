import { useEffect, useRef, useState } from "react";
import { ApiClientError, requestJson } from "./http";

const messages = {
  unavailable: "تعذّر تنفيذ الطلب.",
  invalidResponse: "استجابة السجل غير صالحة.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق.",
    403: "يتطلب الطلب جلسة المؤسس مع التحقق متعدد العوامل.",
    409: "تغيّرت حالة السجل. أعد تحميله.",
    503: "هذه الوظيفة غير مفعّلة.",
  },
};

export function founderGet<T>(
  path: string,
  signal: AbortSignal,
  parse: (value: unknown) => T,
) {
  return requestJson(path, { method: "GET", signal }, parse, messages);
}

export function founderPost<T>(
  path: string,
  signal: AbortSignal,
  payload: object,
  parse: (value: unknown) => T,
) {
  return requestJson(
    path,
    {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    parse,
    messages,
  );
}

export function useFounderMutation(
  clear: () => void,
  onDenied?: (message: string) => void,
) {
  const active = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError(null);
    try {
      await action(controller.signal);
    } catch (reason) {
      if (!controller.signal.aborted) {
        clear();
        if (
          reason instanceof ApiClientError &&
          (reason.status === 401 || reason.status === 403)
        )
          onDenied?.(reason.message);
        setError(
          reason instanceof ApiClientError ? reason.message : messages.unavailable,
        );
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return { busy, error, run };
}
