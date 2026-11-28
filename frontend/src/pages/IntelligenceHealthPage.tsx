import { useEffect, useRef, useState } from "react";
import { ApiClientError, requestJson } from "../services/http";

const labels = {
  pass: "اجتاز التحقق",
  fail: "لم يجتز التحقق",
  degraded: "تحقق متدهور",
};
type Validation = keyof typeof labels;
const keys = Object.keys(labels) as Validation[];
const messages = {
  unavailable: "تعذّر تحميل مؤشرات التحليل.",
  invalidResponse: "استجابة المؤشرات غير صالحة.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق.",
    403: "يتطلب العرض جلسة المؤسس مع التحقق متعدد العوامل.",
  },
};

function parseActivity(value: unknown): Record<Validation, number> {
  if (!value || typeof value !== "object") throw new Error("Malformed activity");
  const data = value as Record<string, unknown>;
  if (
    data.contract_version !== "1.0" ||
    data.scope !== "application_instance_demo_api" ||
    data.calibration !== "uncalibrated" ||
    !data.validation_counts ||
    typeof data.validation_counts !== "object"
  )
    throw new Error("Malformed activity");
  const counts = data.validation_counts as Record<string, unknown>;
  return Object.fromEntries(
    keys.map((key) => {
      const count = counts[key];
      if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0)
        throw new Error("Invalid count");
      return [key, count];
    }),
  ) as Record<Validation, number>;
}

export function IntelligenceHealthPage() {
  const active = useRef<AbortController | null>(null);
  const [counts, setCounts] = useState<Record<Validation, number> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  useEffect(() => () => active.current?.abort(), []);

  async function load() {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setCounts(null);
    setError(null);
    setLoading(true);
    try {
      const data = await requestJson(
        "/founder/intelligence-health/analysis-activity",
        { method: "GET", signal: controller.signal },
        parseActivity,
        messages,
      );
      if (!controller.signal.aborted) setCounts(data);
    } catch (reason) {
      if (!controller.signal.aborted)
        setError(
          reason instanceof ApiClientError ? reason.message : messages.unavailable,
        );
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>صحة التحليل</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="intelligence-activity">
        <h2 id="intelligence-activity">التحقق من نتائج التحليل التجريبي</h2>
        <p>
          يعرض عدد نتائج المسار التجريبي في نسخة التطبيق العاملة فقط. لا يقيس دقة
          التحليل أو ربحه، والثقة غير معايرة.
        </p>
        <button disabled={loading} onClick={() => void load()}>
          تحميل مؤشرات التحقق
        </button>
        {loading && <p role="status">جارٍ التحميل…</p>}
        {error && <p role="alert">{error}</p>}
        {counts &&
          (keys.every((key) => counts[key] === 0) ? (
            <p role="status">لا توجد نتائج تحليل تجريبي مرصودة في هذه النسخة.</p>
          ) : (
            <dl>
              {keys.map((key) => (
                <div className="flex justify-between gap-3" key={key}>
                  <dt>{labels[key]}</dt>
                  <dd>{counts[key]}</dd>
                </div>
              ))}
            </dl>
          ))}
      </section>
    </div>
  );
}
