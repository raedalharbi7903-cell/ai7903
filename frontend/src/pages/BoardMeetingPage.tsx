import { useState } from "react";
import {
  founderGet,
  founderPost,
  useFounderMutation,
} from "../services/founderRecords";
import { parseHistoryPage, validHistoryId } from "../types/history";
import type { HistoryCursor } from "../types/history";

const path = "/founder/board-meetings";
function header(value: unknown) {
  const row = value as Record<string, unknown> | null;
  if (
    !row ||
    !validHistoryId(row.id) ||
    typeof row.title !== "string" ||
    !row.title.trim() ||
    [...row.title].length > 160
  )
    throw new Error("Invalid meeting");
  return { id: row.id, title: row.title };
}
function meeting(value: unknown) {
  const identity = header(value);
  const row = value as Record<string, unknown>;
  if (
    typeof row.agenda !== "string" ||
    !row.agenda.trim() ||
    [...row.agenda].length > 4000 ||
    (row.minutes !== null &&
      (typeof row.minutes !== "string" || [...row.minutes].length > 8000)) ||
    !Array.isArray(row.decisions) ||
    row.decisions.length > 20 ||
    row.decisions.some(
      (decision: unknown) =>
        typeof decision !== "string" || !decision.trim() || [...decision].length > 2000,
    )
  )
    throw new Error("Invalid meeting detail");
  return {
    ...identity,
    agenda: row.agenda,
    minutes: row.minutes,
    decisions: row.decisions as string[],
  };
}
function page(value: unknown) {
  const metadata = parseHistoryPage(value);
  return {
    items: (value as { items: unknown[] }).items.map(header),
    next_cursor: metadata.next_cursor,
  };
}

export function BoardMeetingPage() {
  const [records, setRecords] = useState<ReturnType<typeof page> | null>(null);
  const [selected, setSelected] = useState<ReturnType<typeof meeting> | null>(null);
  const [title, setTitle] = useState("");
  const [agenda, setAgenda] = useState("");
  const [minutes, setMinutes] = useState("");
  const [decision, setDecision] = useState("");
  const { busy, error, run } = useFounderMutation(() => {
    setRecords(null);
    setSelected(null);
    setTitle("");
    setAgenda("");
    setMinutes("");
    setDecision("");
  });
  function list(cursor?: HistoryCursor) {
    const query = new URLSearchParams({ limit: "20" });
    if (cursor) {
      query.set("before_id", cursor.id);
      query.set("before_created_at", cursor.created_at);
    }
    return run(async (signal) => {
      const result = await founderGet(`${path}?${query}`, signal, page);
      if (!signal.aborted) setRecords(result);
    });
  }
  function load(id: string) {
    return run(async (signal) => {
      const result = await founderGet(`${path}/${id}`, signal, meeting);
      if (result.id !== id) throw new Error("Mismatched meeting");
      if (!signal.aborted) {
        setSelected(result);
        setMinutes("");
        setDecision("");
      }
    });
  }
  function save(kind: "minutes" | "decisions", id: string, value: string) {
    return run(async (signal) => {
      const result = await founderPost(
        `${path}/${id}/${kind}`,
        signal,
        kind === "minutes" ? { minutes: value } : { decision: value },
        meeting,
      );
      if (
        result.id !== id ||
        (kind === "minutes"
          ? result.minutes !== value
          : result.decisions.at(-1) !== value)
      )
        throw new Error("Meeting write mismatch");
      if (!signal.aborted) {
        setSelected(result);
        setMinutes("");
        setDecision("");
      }
    });
  }
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>اجتماعات مجلس الإدارة</h1>
        <p>سجل يدوي للمؤسس. لا مشاركين خارجيين، ولا تنفيذ للقرارات المسجلة.</p>
      </header>
      {busy && <p role="status">جارٍ تنفيذ الطلب…</p>}
      {error && <p role="alert">{error}</p>}
      <section className="panel space-y-3">
        <h2>اجتماع جديد</h2>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async (signal) => {
              const result = await founderPost(
                path,
                signal,
                { title, agenda },
                meeting,
              );
              if (!signal.aborted) {
                setSelected(result);
                setTitle("");
                setAgenda("");
                setMinutes("");
                setDecision("");
                setRecords(null);
              }
            });
          }}
        >
          <label className="block">
            عنوان الاجتماع
            <input
              maxLength={160}
              required
              disabled={busy}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label className="block">
            جدول الأعمال
            <textarea
              maxLength={4000}
              required
              disabled={busy}
              value={agenda}
              onChange={(e) => setAgenda(e.target.value)}
            />
          </label>
          <button type="submit" disabled={busy || !title.trim() || !agenda.trim()}>
            حفظ جدول الأعمال
          </button>
        </form>
      </section>
      <section className="panel space-y-3">
        <h2>سجل الاجتماعات</h2>
        <button disabled={busy} onClick={() => void list()}>
          تحميل الاجتماعات
        </button>
        {records &&
          (records.items.length === 0 ? (
            <p>لا توجد اجتماعات متاحة.</p>
          ) : (
            <ul>
              {records.items.map((row) => (
                <li key={row.id}>
                  <button disabled={busy} onClick={() => void load(row.id)}>
                    {row.title}
                  </button>
                </li>
              ))}
            </ul>
          ))}
        {records?.next_cursor && (
          <button disabled={busy} onClick={() => void list(records.next_cursor!)}>
            الصفحة التالية
          </button>
        )}
      </section>
      {selected && (
        <section className="panel space-y-3" aria-label="تفاصيل الاجتماع">
          <h2>{selected.title}</h2>
          <p className="whitespace-pre-wrap break-words">{selected.agenda}</p>
          <h3>المحضر</h3>
          {selected.minutes !== null ? (
            <p className="whitespace-pre-wrap break-words">{selected.minutes}</p>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void save("minutes", selected.id, minutes);
              }}
            >
              <label className="block">
                نص المحضر
                <textarea
                  required
                  maxLength={8000}
                  disabled={busy}
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                />
              </label>
              <button type="submit" disabled={busy || !minutes.trim()}>
                تسجيل المحضر
              </button>
            </form>
          )}
          <h3>القرارات المسجلة</h3>
          <ol>
            {selected.decisions.map((item, index) => (
              <li className="whitespace-pre-wrap break-words" key={index}>
                {item}
              </li>
            ))}
          </ol>
          {selected.decisions.length < 20 && (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void save("decisions", selected.id, decision);
              }}
            >
              <label className="block">
                نص القرار
                <textarea
                  required
                  maxLength={2000}
                  disabled={busy}
                  value={decision}
                  onChange={(e) => setDecision(e.target.value)}
                />
              </label>
              <button type="submit" disabled={busy || !decision.trim()}>
                تسجيل قرار الاجتماع
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
