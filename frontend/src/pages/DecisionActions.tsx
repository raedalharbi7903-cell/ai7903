import { useState } from "react";
import {
  founderGet,
  founderPost,
  useFounderMutation,
} from "../services/founderRecords";
import {
  parseHistoryPage,
  validAwareTimestamp,
  validHistoryId,
} from "../types/history";
import type { HistoryCursor } from "../types/history";

function parseAction(value: unknown, proposalId: string) {
  const row = value as Record<string, unknown> | null;
  if (
    !row ||
    !validHistoryId(row.id) ||
    row.proposal_id !== proposalId ||
    typeof row.title !== "string" ||
    !row.title.trim() ||
    [...row.title].length > 160 ||
    typeof row.details !== "string" ||
    !row.details.trim() ||
    [...row.details].length > 4000 ||
    !validAwareTimestamp(row.created_at) ||
    !validAwareTimestamp(row.expires_at) ||
    Date.parse(row.expires_at) <= Date.parse(row.created_at) ||
    (row.outcome !== null &&
      row.outcome !== "completed" &&
      row.outcome !== "cancelled") ||
    (row.outcome === null
      ? row.resolved_at !== null || row.rationale !== null
      : !validAwareTimestamp(row.resolved_at) ||
        Date.parse(row.resolved_at) < Date.parse(row.created_at) ||
        Date.parse(row.resolved_at) >= Date.parse(row.expires_at) ||
        typeof row.rationale !== "string" ||
        !row.rationale.trim() ||
        [...row.rationale].length > 4000)
  )
    throw new Error("Invalid action");
  return {
    id: row.id,
    title: row.title,
    details: row.details,
    outcome: row.outcome,
    rationale: typeof row.rationale === "string" ? row.rationale : null,
  };
}
type Action = ReturnType<typeof parseAction>;

export function DecisionActions({
  proposalId,
  onDenied,
}: {
  proposalId: string;
  onDenied: (message: string) => void;
}) {
  const path = `/founder/decisions/proposals/${proposalId}/actions`;
  const [page, setPage] = useState<{
    items: Action[];
    next_cursor: HistoryCursor | null;
  } | null>(null);
  const [record, setRecord] = useState<Action | null>(null);
  const [title, setTitle] = useState("");
  const [details, setDetails] = useState("");
  const [outcome, setOutcome] = useState("");
  const [rationale, setRationale] = useState("");
  const { busy, error, run } = useFounderMutation(() => {
    setPage(null);
    setRecord(null);
    setTitle("");
    setDetails("");
    setOutcome("");
    setRationale("");
  }, onDenied);
  function load(cursor?: HistoryCursor) {
    const query = new URLSearchParams({ limit: "20" });
    if (cursor) {
      query.set("before_created_at", cursor.created_at);
      query.set("before_id", cursor.id);
    }
    return run(async (signal) => {
      const next = await founderGet(`${path}?${query}`, signal, (value) => {
        const { next_cursor } = parseHistoryPage(value);
        return {
          items: (value as { items: unknown[] }).items.map((row) =>
            parseAction(row, proposalId),
          ),
          next_cursor,
        };
      });
      if (!signal.aborted) setPage(next);
    });
  }
  return (
    <section className="panel space-y-3" aria-label="متابعة إجراءات القرار">
      <h3>متابعة إجراءات القرار</h3>
      <p>
        يسجل هذا المسار المتابعة اليدوية فقط، ولا ينفّذ الإجراء أو يثبت تنفيذه خارج
        المنصة.
      </p>
      {busy && <p role="status">جارٍ تنفيذ طلب المتابعة…</p>}
      {error && <p role="alert">{error}</p>}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void run(async (signal) => {
            const result = await founderPost(
              path,
              signal,
              { title, details },
              (value) => parseAction(value, proposalId),
            );
            if (result.outcome !== null) throw new Error("Unexpected resolved action");
            if (!signal.aborted) {
              setRecord(result);
              setPage(null);
              setTitle("");
              setDetails("");
              setOutcome("");
              setRationale("");
            }
          });
        }}
      >
        <label className="block">
          عنوان المتابعة
          <input
            required
            maxLength={160}
            disabled={busy}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <label className="block">
          تفاصيل المتابعة
          <textarea
            required
            maxLength={4000}
            disabled={busy}
            value={details}
            onChange={(e) => setDetails(e.target.value)}
          />
        </label>
        <button type="submit" disabled={busy || !title.trim() || !details.trim()}>
          حفظ المتابعة
        </button>
      </form>
      <button disabled={busy} onClick={() => void load()}>
        تحميل المتابعات
      </button>
      {page &&
        (page.items.length === 0 ? (
          <p>لا توجد متابعات متاحة.</p>
        ) : (
          <ul>
            {page.items.map((item) => (
              <li key={item.id}>
                <button
                  disabled={busy}
                  onClick={() => {
                    setRecord(item);
                    setOutcome("");
                    setRationale("");
                  }}
                >
                  {item.title}
                </button>
              </li>
            ))}
          </ul>
        ))}
      {page?.next_cursor && (
        <button disabled={busy} onClick={() => void load(page.next_cursor!)}>
          صفحة المتابعات التالية
        </button>
      )}
      {record && (
        <div className="space-y-3">
          <h4>{record.title}</h4>
          <p className="whitespace-pre-wrap break-words">{record.details}</p>
          {record.outcome ? (
            <p className="whitespace-pre-wrap break-words">
              {record.outcome === "completed"
                ? "أبلغ المؤسس بالإكمال"
                : "ألغى المؤسس المتابعة"}{" "}
              — {record.rationale}
            </p>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                if (
                  (outcome !== "completed" && outcome !== "cancelled") ||
                  !rationale.trim()
                )
                  return;
                void run(async (signal) => {
                  const result = await founderPost(
                    `${path}/${record.id}/resolution`,
                    signal,
                    { outcome, rationale },
                    (value) => parseAction(value, proposalId),
                  );
                  if (result.id !== record.id || result.outcome !== outcome)
                    throw new Error("Mismatched resolution");
                  if (!signal.aborted) {
                    setRecord(result);
                    setPage(null);
                    setOutcome("");
                    setRationale("");
                  }
                });
              }}
            >
              <label className="block">
                نتيجة المتابعة
                <select
                  required
                  disabled={busy}
                  value={outcome}
                  onChange={(e) => setOutcome(e.target.value)}
                >
                  <option value="">اختر النتيجة</option>
                  <option value="completed">أُكملت يدويًا</option>
                  <option value="cancelled">أُلغيت</option>
                </select>
              </label>
              <label className="block">
                مبرر النتيجة
                <textarea
                  required
                  maxLength={4000}
                  disabled={busy}
                  value={rationale}
                  onChange={(e) => setRationale(e.target.value)}
                />
              </label>
              <button type="submit" disabled={busy || !outcome || !rationale.trim()}>
                تسجيل نتيجة المتابعة
              </button>
            </form>
          )}
        </div>
      )}
    </section>
  );
}
