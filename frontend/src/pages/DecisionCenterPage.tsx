import { useEffect, useRef, useState } from "react";
import { DecisionActions } from "./DecisionActions";
import { ApiClientError, requestJson } from "../services/http";
import {
  parseHistoryPage,
  validAwareTimestamp,
  validHistoryId,
} from "../types/history";
import type { HistoryCursor } from "../types/history";

const path = "/founder/decisions/proposals";
const labels = { pending: "قيد المراجعة", approved: "مقبول", rejected: "مرفوض" };
type Status = keyof typeof labels;
type Outcome = Exclude<Status, "pending">;
const messages = {
  unavailable: "تعذّر تنفيذ الطلب.",
  invalidResponse: "استجابة سجل القرارات غير صالحة.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق.",
    403: "يتطلب الطلب جلسة المؤسس مع التحقق متعدد العوامل.",
    409: "سُجّل قرار نهائي مسبقًا؛ أعد تحميل السجل.",
    503: "سجل القرارات غير مفعّل.",
  },
};
function bounded(value: unknown, maximum: number): value is string {
  return (
    typeof value === "string" && value.trim().length > 0 && [...value].length <= maximum
  );
}
function parseProposal(value: unknown) {
  const row = value as Record<string, unknown> | null;
  if (
    !row ||
    !validHistoryId(row.id) ||
    !validAwareTimestamp(row.created_at) ||
    !validAwareTimestamp(row.expires_at) ||
    Date.parse(row.expires_at) <= Date.parse(row.created_at) ||
    !bounded(row.title, 160) ||
    !bounded(row.summary, 4000) ||
    !bounded(row.risk_classification, 80) ||
    (row.status !== "pending" && row.status !== "approved" && row.status !== "rejected")
  )
    throw new Error("Invalid proposal");
  if (
    row.status === "pending"
      ? row.decided_at !== null || row.rationale !== null
      : !validAwareTimestamp(row.decided_at) ||
        !bounded(row.rationale, 4000) ||
        Date.parse(row.decided_at) < Date.parse(row.created_at) ||
        Date.parse(row.decided_at) >= Date.parse(row.expires_at)
  )
    throw new Error("Invalid proposal state");
  return {
    id: row.id,
    title: row.title,
    summary: row.summary,
    risk: row.risk_classification,
    status: row.status as Status,
    rationale: typeof row.rationale === "string" ? row.rationale : null,
  };
}
type Proposal = ReturnType<typeof parseProposal>;
function parsePage(value: unknown) {
  const { next_cursor } = parseHistoryPage(value);
  const { items } = value as { items: unknown[] };
  return { items: items.map(parseProposal), next_cursor };
}
function post<T>(
  url: string,
  value: object,
  signal: AbortSignal,
  parse: (raw: unknown) => T,
) {
  return requestJson(
    url,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(value),
      signal,
    },
    parse,
    messages,
  );
}

export function DecisionCenterPage() {
  const active = useRef<AbortController | null>(null);
  const [page, setPage] = useState<ReturnType<typeof parsePage> | null>(null);
  const [selected, setSelected] = useState<Proposal | null>(null);
  const [draft, setDraft] = useState({
    title: "",
    summary: "",
    risk_classification: "",
  });
  const [rationale, setRationale] = useState("");
  const [outcome, setOutcome] = useState<Outcome | "">("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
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
        setPage(null);
        setSelected(null);
        setRationale("");
        setOutcome("");
        if (reason instanceof ApiClientError && [401, 403].includes(reason.status ?? 0))
          setDraft({ title: "", summary: "", risk_classification: "" });
        setError(
          reason instanceof ApiClientError ? reason.message : messages.unavailable,
        );
      }
    } finally {
      active.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  function list(cursor?: HistoryCursor) {
    const query = new URLSearchParams({ limit: "20" });
    if (cursor) {
      query.set("before_id", cursor.id);
      query.set("before_created_at", cursor.created_at);
    }
    return run(async (signal) => {
      const result = await requestJson(
        `${path}?${query}`,
        { method: "GET", signal },
        parsePage,
        messages,
      );
      if (!signal.aborted) setPage(result);
    });
  }
  function open(id: string) {
    return run(async (signal) => {
      const result = await requestJson(
        `${path}/${id}`,
        { method: "GET", signal },
        parseProposal,
        messages,
      );
      if (result.id !== id) throw new Error("Mismatched proposal");
      if (!signal.aborted) {
        setSelected(result);
        setOutcome("");
        setRationale("");
      }
    });
  }
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مركز القرارات</h1>
        <p>سجل يدوي للمؤسس فقط. تسجيل القرار لا ينفّذ إجراءً ولا يمنح صلاحيات.</p>
      </header>
      {busy && <p role="status">جارٍ تنفيذ الطلب…</p>}
      {error && <p role="alert">{error}</p>}
      <section className="panel space-y-3">
        <h2>مقترح جديد</h2>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async (signal) => {
              const result = await post(path, draft, signal, parseProposal);
              if (result.status !== "pending") throw new Error("Unexpected state");
              if (!signal.aborted) {
                setSelected(result);
                setPage(null);
                setOutcome("");
                setRationale("");
                setDraft({ title: "", summary: "", risk_classification: "" });
              }
            });
          }}
        >
          <label className="block">
            العنوان
            <input
              required
              maxLength={160}
              value={draft.title}
              disabled={busy}
              onChange={(e) => setDraft({ ...draft, title: e.target.value })}
            />
          </label>
          <label className="block">
            ملخص المقترح
            <textarea
              required
              maxLength={4000}
              value={draft.summary}
              disabled={busy}
              onChange={(e) => setDraft({ ...draft, summary: e.target.value })}
            />
          </label>
          <label className="block">
            تصنيف المخاطر الذي تحدده
            <input
              required
              maxLength={80}
              value={draft.risk_classification}
              disabled={busy}
              onChange={(e) =>
                setDraft({ ...draft, risk_classification: e.target.value })
              }
            />
          </label>
          <button
            type="submit"
            disabled={busy || Object.values(draft).some((value) => !value.trim())}
          >
            حفظ المقترح
          </button>
        </form>
      </section>
      <section className="panel space-y-3">
        <h2>سجل المقترحات والقرارات</h2>
        <button disabled={busy} onClick={() => void list()}>
          تحميل السجل
        </button>
        {page &&
          (page.items.length === 0 ? (
            <p>لا توجد مقترحات في هذه الصفحة.</p>
          ) : (
            <ul>
              {page.items.map((item) => (
                <li key={item.id}>
                  <button disabled={busy} onClick={() => void open(item.id)}>
                    {item.title}
                  </button>{" "}
                  — {labels[item.status]}
                </li>
              ))}
            </ul>
          ))}
        {page?.next_cursor && (
          <button disabled={busy} onClick={() => void list(page.next_cursor!)}>
            الصفحة التالية
          </button>
        )}
      </section>
      {selected && (
        <section className="panel space-y-3" aria-label="تفاصيل المقترح">
          <h2>{selected.title}</h2>
          <p>{labels[selected.status]}</p>
          {selected.status === "approved" && (
            <DecisionActions
              key={selected.id}
              proposalId={selected.id}
              onDenied={(message) => {
                active.current?.abort();
                setBusy(false);
                setSelected(null);
                setPage(null);
                setOutcome("");
                setRationale("");
                setDraft({ title: "", summary: "", risk_classification: "" });
                setError(message);
              }}
            />
          )}
          <p className="whitespace-pre-wrap break-words">{selected.summary}</p>
          <p>تصنيف المخاطر: {selected.risk}</p>
          {selected.rationale && (
            <p className="whitespace-pre-wrap break-words">{selected.rationale}</p>
          )}
          {selected.status === "pending" && (
            <form
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault();
                if (!outcome || !rationale.trim()) return;
                void run(async (signal) => {
                  const result = await post(
                    `${path}/${selected.id}/decision`,
                    { outcome, rationale },
                    signal,
                    parseProposal,
                  );
                  if (result.id !== selected.id || result.status !== outcome)
                    throw new Error("Mismatched decision");
                  if (!signal.aborted) {
                    setSelected(result);
                    setPage(null);
                    setOutcome("");
                    setRationale("");
                  }
                });
              }}
            >
              <label className="block">
                النتيجة
                <select
                  disabled={busy}
                  value={outcome}
                  required
                  onChange={(e) => {
                    const value = e.target.value;
                    if (value === "" || value === "approved" || value === "rejected")
                      setOutcome(value);
                  }}
                >
                  <option value="">اختر النتيجة</option>
                  <option value="approved">قبول</option>
                  <option value="rejected">رفض</option>
                </select>
              </label>
              <label className="block">
                مبرر القرار
                <textarea
                  required
                  maxLength={4000}
                  value={rationale}
                  disabled={busy}
                  onChange={(e) => setRationale(e.target.value)}
                />
              </label>
              <button type="submit" disabled={busy || !outcome || !rationale.trim()}>
                تسجيل القرار النهائي
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
