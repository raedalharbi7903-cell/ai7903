import { useEffect, useRef, useState } from "react";
import { ApiClientError } from "../services/http";
import {
  createSupportTicket,
  replyToSupportTicket,
  requestSupportDetail,
  requestSupportPage,
  supportMessages,
  updateFounderTicketStatus,
} from "../services/support";
import type { SupportDetail, SupportPage as TicketPage } from "../types/support";
import type { HistoryCursor } from "../types/history";
import { formatUtcTimestamp } from "../i18n/ar";

export function SupportPage({ founder = false }: { founder?: boolean }) {
  const [page, setPage] = useState<TicketPage | null>(null);
  const [detail, setDetail] = useState<SupportDetail | null>(null);
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function perform(action: (signal: AbortSignal) => Promise<void>) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action(controller.signal);
    } catch (reason) {
      if (!controller.signal.aborted) {
        setPage(null);
        setDetail(null);
        setReply("");
        if (
          reason instanceof ApiClientError &&
          [401, 403].includes(reason.status ?? 0)
        ) {
          setSubject("");
          setBody("");
        }
        setError(
          reason instanceof ApiClientError
            ? reason.message
            : supportMessages.unavailable,
        );
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  function loadPage(cursor?: HistoryCursor) {
    return perform(async (signal) => {
      const value = await requestSupportPage(cursor, signal, founder);
      if (!signal.aborted) setPage(value);
    });
  }
  function loadDetail(id: string, cursor?: HistoryCursor) {
    return perform(async (signal) => {
      const value = await requestSupportDetail(id, cursor, signal, founder);
      if (!signal.aborted) {
        setDetail(value);
        setReply("");
      }
    });
  }
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>{founder ? "إدارة تذاكر الدعم" : "تذاكر الدعم"}</h1>
        <p>
          {founder
            ? "يتطلب عرض المراسلات وإدارتها جلسة المؤسس مع التحقق متعدد العوامل."
            : "مراسلات خاصة بحسابك، تُحمّل وتُرسل بطلب صريح فقط."}
        </p>
      </header>
      <aside className="panel" aria-label="حدود خدمة الدعم">
        <p>
          لا ترسل كلمات مرور أو رموز تحقق أو مفاتيح خاصة أو بيانات دفع. لا توجد مرفقات
          أو محادثة استثمارية أو تحليل سوق في هذا المسار. لا تُرسل الرسائل إلى مزوّد
          ذكاء اصطناعي خارجي.
        </p>
        <p>
          تفعيل الهوية والاحتفاظ بالبيانات يتطلب إعداداً معتمداً. لا يعني تسجيل التذكرة
          ضمان وقت استجابة أو استرداد مبلغ.
        </p>
      </aside>
      {busy && <p role="status">جارٍ تنفيذ طلب الدعم…</p>}
      {error && (
        <p className="panel" role="alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {!founder && (
        <section className="panel" aria-labelledby="new-support">
          <h2 id="new-support">تذكرة جديدة</h2>
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              void perform(async (signal) => {
                const value = await createSupportTicket(subject, body, signal);
                if (!signal.aborted) {
                  setDetail(value);
                  setPage(null);
                  setSubject("");
                  setBody("");
                  setReply("");
                  setNotice("حُفظت التذكرة في سجل الدعم.");
                }
              });
            }}
          >
            <label className="block">
              عنوان التذكرة
              <input
                className="block w-full"
                required
                maxLength={160}
                value={subject}
                disabled={busy}
                onChange={(event) => setSubject(event.target.value)}
              />
            </label>
            <label className="block">
              وصف المشكلة
              <textarea
                className="block w-full"
                required
                maxLength={4000}
                rows={5}
                value={body}
                disabled={busy}
                onChange={(event) => setBody(event.target.value)}
              />
            </label>
            <button type="submit" disabled={busy || !subject.trim() || !body.trim()}>
              حفظ التذكرة
            </button>
          </form>
        </section>
      )}
      <section className="panel" aria-labelledby="support-list">
        <h2 id="support-list">سجل التذاكر</h2>
        <button disabled={busy} onClick={() => void loadPage()}>
          تحميل التذاكر
        </button>
        {page && (
          <>
            <ul className="space-y-3">
              {page.items.map((ticket) => (
                <li key={ticket.id}>
                  <button disabled={busy} onClick={() => void loadDetail(ticket.id)}>
                    {ticket.subject}
                  </button>{" "}
                  — {ticket.status === "open" ? "مفتوحة" : "مغلقة"}
                </li>
              ))}
            </ul>
            {page.items.length === 0 && <p>لا توجد تذاكر متاحة في هذه الصفحة.</p>}
            {page.next_cursor && (
              <button disabled={busy} onClick={() => void loadPage(page.next_cursor!)}>
                صفحة التذاكر التالية
              </button>
            )}
          </>
        )}
      </section>
      {detail && (
        <section className="panel space-y-4" aria-labelledby="support-detail">
          <h2 id="support-detail">تفاصيل التذكرة</h2>
          <h3>{detail.ticket.subject}</h3>
          <p>{detail.ticket.status === "open" ? "مفتوحة" : "مغلقة"}</p>
          <p>
            آخر تحديث:{" "}
            <time dateTime={detail.ticket.updated_at}>
              {formatUtcTimestamp(detail.ticket.updated_at)}
            </time>
          </p>
          <button disabled={busy} onClick={() => void loadDetail(detail.ticket.id)}>
            تحديث التذكرة
          </button>
          {founder && (
            <button
              disabled={busy}
              onClick={() =>
                void perform(async (signal) => {
                  const status = detail.ticket.status === "open" ? "closed" : "open";
                  const ticket = await updateFounderTicketStatus(
                    detail.ticket.id,
                    status,
                    signal,
                  );
                  if (!signal.aborted) {
                    setDetail({ ...detail, ticket });
                    setPage(null);
                    setReply("");
                    setNotice("حُدّثت حالة التذكرة.");
                  }
                })
              }
            >
              {detail.ticket.status === "open" ? "إغلاق التذكرة" : "إعادة فتح التذكرة"}
            </button>
          )}
          <p>تُعرض الرسائل الأحدث أولاً.</p>
          <ol className="space-y-4">
            {detail.messages.map((message) => (
              <li key={message.id}>
                <p>
                  {message.author === "customer"
                    ? founder
                      ? "رسالة العميل"
                      : "رسالتك"
                    : "رد المؤسس"}{" "}
                  —{" "}
                  <time dateTime={message.created_at}>
                    {formatUtcTimestamp(message.created_at)}
                  </time>
                </p>
                <p className="whitespace-pre-wrap break-words">{message.body}</p>
              </li>
            ))}
          </ol>
          {detail.messages.length === 0 && <p>لا توجد رسائل في هذه الصفحة.</p>}
          {detail.next_cursor && (
            <button
              disabled={busy}
              onClick={() => void loadDetail(detail.ticket.id, detail.next_cursor!)}
            >
              رسائل أقدم
            </button>
          )}
          {detail.ticket.status === "open" && (
            <form
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault();
                void perform(async (signal) => {
                  await replyToSupportTicket(detail.ticket.id, reply, signal, founder);
                  if (signal.aborted) return;
                  setReply("");
                  setNotice("حُفظ ردك؛ يمكنك تحديث التذكرة لعرض السجل.");
                  const value = await requestSupportDetail(
                    detail.ticket.id,
                    undefined,
                    signal,
                    founder,
                  );
                  if (!signal.aborted) setDetail(value);
                });
              }}
            >
              <label className="block">
                رسالة متابعة
                <textarea
                  className="block w-full"
                  required
                  maxLength={4000}
                  rows={4}
                  value={reply}
                  disabled={busy}
                  onChange={(event) => setReply(event.target.value)}
                />
              </label>
              <button disabled={busy || !reply.trim()} type="submit">
                إرسال المتابعة
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
