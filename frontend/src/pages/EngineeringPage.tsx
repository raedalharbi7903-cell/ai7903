import { useEffect, useRef, useState } from "react";
import { ApiClientError, requestJson } from "../services/http";

const messages = {
  unavailable: "تعذّر فحص الاتصال.",
  invalidResponse: "استجابة الفحص غير صالحة.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق.",
    403: "يتطلب الفحص حساب المؤسس مع التحقق متعدد العوامل.",
  },
};

function parseStatus(value: unknown): "reachable" | "unavailable" {
  if (typeof value === "object" && value !== null) {
    const status = value as Record<string, unknown>;
    if (
      status.contract_version === "1.0" &&
      status.api === "reachable" &&
      (status.database === "reachable" || status.database === "unavailable")
    )
      return status.database;
  }
  throw new Error("Invalid engineering status");
}

export function EngineeringPage() {
  const active = useRef<AbortController | null>(null);
  const [database, setDatabase] = useState<ReturnType<typeof parseStatus> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  async function check() {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setDatabase(null);
    setError(null);
    try {
      const result = await requestJson(
        "/founder/engineering/status",
        { method: "GET", signal: controller.signal },
        parseStatus,
        messages,
      );
      if (!controller.signal.aborted) setDatabase(result);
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

  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مركز الهندسة</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="engineering-connectivity">
        <h2 id="engineering-connectivity">فحص الاتصال</h2>
        <p>
          يفحص استجابة التطبيق واتصال قاعدة البيانات فقط. لا يقيس صحة التحليل أو جاهزية
          النشر.
        </p>
        <button disabled={busy} onClick={() => void check()}>
          فحص الاتصال الآن
        </button>
        {busy && <p role="status">جارٍ الفحص…</p>}
        {error && <p role="alert">{error}</p>}
        {database && (
          <div role="status">
            <p>التطبيق استجاب للفحص.</p>
            <p>
              {database === "reachable"
                ? "اتصال قاعدة البيانات متاح."
                : "تعذّر الاتصال بقاعدة البيانات."}
            </p>
          </div>
        )}
      </section>
    </div>
  );
}
