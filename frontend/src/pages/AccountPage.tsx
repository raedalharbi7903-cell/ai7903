import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { formatUtcTimestamp } from "../i18n/ar";
import { ApiClientError, requestJson } from "../services/http";
import { validAwareTimestamp } from "../types/history";

const messages = {
  unavailable: "تعذّر التحقق من الجلسة. حاول مجدداً.",
  invalidResponse: "استجابة الجلسة غير صالحة.",
  statuses: { 401: "لا توجد جلسة موثوقة متاحة." },
};

export function parseSession(value: unknown): string {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new Error("Invalid account session");
  const session = value as Record<string, unknown>;
  if (
    session.contract_version !== "1.0" ||
    session.email_verified !== true ||
    !validAwareTimestamp(session.expires_at) ||
    Date.parse(session.expires_at) <= Date.now()
  )
    throw new Error("Invalid account session");
  return session.expires_at;
}

export function AccountPage() {
  const active = useRef<AbortController | null>(null);
  const [expiration, setExpiration] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (!expiration) return;
    const remaining = () => Date.parse(expiration) - Date.now();
    let timer: ReturnType<typeof setTimeout>;
    function check() {
      const delay = remaining();
      if (delay <= 0) setExpiration(null);
      else timer = setTimeout(check, Math.min(delay, 2_147_483_647));
    }
    check();
    return () => clearTimeout(timer);
  }, [expiration]);

  async function checkSession() {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setLoading(true);
    setExpiration(null);
    setError(null);
    try {
      const result = await requestJson(
        "/account/session",
        {
          method: "GET",
          signal: controller.signal,
        },
        parseSession,
        messages,
      );
      if (!controller.signal.aborted) setExpiration(result);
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
        <h1>الحساب</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="account-session">
        <h2 id="account-session">حالة الجلسة</h2>
        <p>
          يمكنك التحقق من جلسة قائمة. تسجيل الدخول واستعادة الحساب غير مفعّلين في هذه
          النسخة.
        </p>
        <button disabled={loading} onClick={() => void checkSession()}>
          التحقق من الجلسة
        </button>
        {loading && <p role="status">جارٍ التحقق من الجلسة…</p>}
        {error && <p role="alert">{error}</p>}
        {expiration && (
          <p role="status">
            البريد الإلكتروني موثّق. انتهاء الجلسة:{" "}
            <time dateTime={expiration}>{formatUtcTimestamp(expiration)}</time>
          </p>
        )}
      </section>
      <section className="panel" aria-labelledby="account-links">
        <h2 id="account-links">خدمات الحساب</h2>
        <ul className="space-y-2">
          <li>
            <Link to="/subscription">الاشتراك والفوترة</Link>
          </li>
          <li>
            <Link to="/history">سجل التحليلات</Link>
          </li>
          <li>
            <Link to="/watchlist">قائمة المتابعة</Link>
          </li>
          <li>
            <Link to="/support">تذاكر الدعم</Link>
          </li>
        </ul>
      </section>
    </div>
  );
}
