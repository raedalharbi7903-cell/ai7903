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

const countLabels = {
  responses_2xx: "استجابات 2xx",
  responses_4xx: "استجابات 4xx",
  responses_5xx: "استجابات 5xx",
  other_responses: "استجابات أخرى",
  no_status: "طلبات بلا حالة مرصودة",
} as const;
type CountKey = keyof typeof countLabels;

function parseActivity(value: unknown): Record<CountKey, number> {
  if (!value || typeof value !== "object") throw new Error("Invalid activity");
  const payload = value as Record<string, unknown>;
  if (
    payload.contract_version !== "1.0" ||
    payload.scope !== "application_instance" ||
    !payload.counts ||
    typeof payload.counts !== "object"
  )
    throw new Error("Invalid activity");
  const counts = payload.counts as Record<string, unknown>;
  const entries = (Object.keys(countLabels) as CountKey[]).map((key) => {
    const count = counts[key];
    if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0)
      throw new Error("Invalid count");
    return [key, count] as const;
  });
  return Object.fromEntries(entries) as Record<CountKey, number>;
}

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
  const [counts, setCounts] = useState<ReturnType<typeof parseActivity> | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);

  async function check(kind: "status" | "http-activity") {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setDatabase(null);
    setCounts(null);
    setError(null);
    try {
      const request = { method: "GET", signal: controller.signal };
      if (kind === "status") {
        const result = await requestJson(
          "/founder/engineering/status",
          request,
          parseStatus,
          messages,
        );
        if (!controller.signal.aborted) setDatabase(result);
      } else {
        const result = await requestJson(
          "/founder/engineering/http-activity",
          request,
          parseActivity,
          messages,
        );
        if (!controller.signal.aborted) setCounts(result);
      }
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
        <button disabled={busy} onClick={() => void check("status")}>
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
      <section className="panel space-y-3" aria-labelledby="engineering-http-activity">
        <h2 id="engineering-http-activity">نشاط طلبات التطبيق</h2>
        <p>
          عدادات هذه النسخة العاملة من التطبيق فقط؛ تُصفّر عند إعادة التشغيل ولا تمثل
          المنصة كلها.
        </p>
        <button disabled={busy} onClick={() => void check("http-activity")}>
          تحميل عدادات الطلبات
        </button>
        {counts && (
          <dl>
            {(Object.keys(countLabels) as CountKey[]).map((key) => (
              <div key={key} className="flex justify-between gap-3">
                <dt>{countLabels[key]}</dt>
                <dd>{counts[key]}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>
    </div>
  );
}
