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

const root = "/founder/evolution";
const path = root + "/proposals";
const evidenceNames = {
  synthetic_replay: "إعادة التشغيل الاصطناعية",
  disposable_recovery: "استعادة قاعدة اختبار مؤقتة",
};
const outcomes = {
  supported: "مدعوم بالنطاق المسجل",
  inconclusive: "غير حاسم",
  not_supported: "غير مدعوم",
};
type Outcome = keyof typeof outcomes;
type Evidence = keyof typeof evidenceNames;
function object(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value))
    throw new Error("Invalid object");
  return value as Record<string, unknown>;
}
function evidence(value: unknown) {
  const row = object(value);
  if (
    (row.evidence !== "synthetic_replay" && row.evidence !== "disposable_recovery") ||
    typeof row.evidence_sha256 !== "string" ||
    !/^[0-9a-f]{64}$/.test(row.evidence_sha256)
  )
    throw new Error("Invalid evidence");
  return { key: row.evidence as Evidence, digest: row.evidence_sha256 };
}
function catalogue(value: unknown) {
  const body = object(value);
  if (
    body.contract_version !== "1.0" ||
    !Array.isArray(body.items) ||
    body.items.length > 2
  )
    throw new Error("Invalid evidence catalogue");
  const items = body.items.map(evidence);
  if (new Set(items.map((item) => item.key)).size !== items.length)
    throw new Error("Duplicate evidence");
  return items;
}
function text(value: unknown, max: number): value is string {
  return (
    typeof value === "string" && value.trim().length > 0 && [...value].length <= max
  );
}
function proposal(value: unknown) {
  const row = object(value);
  if (
    !validHistoryId(row.id) ||
    !text(row.title, 160) ||
    !text(row.summary, 4000) ||
    !validAwareTimestamp(row.created_at) ||
    !validAwareTimestamp(row.expires_at) ||
    Date.parse(row.expires_at) <= Date.parse(row.created_at) ||
    (row.outcome !== null &&
      row.outcome !== "supported" &&
      row.outcome !== "inconclusive" &&
      row.outcome !== "not_supported")
  )
    throw new Error("Invalid proposal");
  if (
    row.outcome === null
      ? row.rationale !== null || row.evaluated_at !== null
      : !text(row.rationale, 4000) ||
        !validAwareTimestamp(row.evaluated_at) ||
        Date.parse(row.evaluated_at) < Date.parse(row.created_at) ||
        Date.parse(row.evaluated_at) >= Date.parse(row.expires_at)
  )
    throw new Error("Invalid evaluation");
  return {
    id: row.id,
    title: row.title,
    summary: row.summary,
    evidence: evidence(row),
    outcome: row.outcome as Outcome | null,
    rationale: typeof row.rationale === "string" ? row.rationale : null,
  };
}
function page(value: unknown) {
  const result = parseHistoryPage(value);
  return {
    items: (value as { items: unknown[] }).items.map(proposal),
    next_cursor: result.next_cursor,
  };
}

export function EvolutionCenterPage() {
  const [sources, setSources] = useState<ReturnType<typeof catalogue> | null>(null);
  const [records, setRecords] = useState<ReturnType<typeof page> | null>(null);
  const [selected, setSelected] = useState<ReturnType<typeof proposal> | null>(null);
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [source, setSource] = useState("");
  const [outcome, setOutcome] = useState("");
  const [rationale, setRationale] = useState("");
  const { busy, error, run } = useFounderMutation(() => {
    setSources(null);
    setRecords(null);
    setSelected(null);
    setTitle("");
    setSummary("");
    setSource("");
    setOutcome("");
    setRationale("");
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
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مركز التطوير</h1>
        <p>
          مقترحات مرتبطة بأدلة حاضرة في النسخة. التقييم يدوي ولا يغيّر الإنتاج أو يطلق
          إجراءات.
        </p>
      </header>
      {busy && <p role="status">جارٍ تنفيذ الطلب…</p>}
      {error && <p role="alert">{error}</p>}
      <section className="panel space-y-3">
        <h2>مقترح تحسين</h2>
        <button
          disabled={busy}
          onClick={() =>
            void run(async (signal) => {
              const result = await founderGet(root + "/evidence", signal, catalogue);
              if (!signal.aborted) {
                setSources(result);
                setSource("");
              }
            })
          }
        >
          تحميل الأدلة المتاحة
        </button>
        {sources?.length === 0 && <p>لا تتوفر أدلة صالحة لهذه النسخة.</p>}
        {sources && sources.length > 0 && (
          <form
            className="space-y-3"
            onSubmit={(event) => {
              event.preventDefault();
              if (!sources.some((item) => item.key === source)) return;
              void run(async (signal) => {
                const result = await founderPost(
                  path,
                  signal,
                  { title, summary, evidence: source },
                  proposal,
                );
                if (result.evidence.key !== source || result.outcome !== null)
                  throw new Error("Proposal mismatch");
                if (!signal.aborted) {
                  setSelected(result);
                  setRecords(null);
                  setTitle("");
                  setSummary("");
                  setOutcome("");
                  setRationale("");
                }
              });
            }}
          >
            <label className="block">
              عنوان التحسين
              <input
                required
                maxLength={160}
                disabled={busy}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <label className="block">
              ملخص التحسين
              <textarea
                required
                maxLength={4000}
                disabled={busy}
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
              />
            </label>
            <label className="block">
              الدليل
              <select
                required
                disabled={busy}
                value={source}
                onChange={(e) => setSource(e.target.value)}
              >
                <option value="">اختر دليلًا</option>
                {sources.map((item) => (
                  <option key={item.key} value={item.key}>
                    {evidenceNames[item.key]}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="submit"
              disabled={busy || !title.trim() || !summary.trim() || !source}
            >
              حفظ مقترح التحسين
            </button>
          </form>
        )}
      </section>
      <section className="panel space-y-3">
        <h2>سجل مقترحات التحسين</h2>
        <button disabled={busy} onClick={() => void list()}>
          تحميل المقترحات
        </button>
        {records &&
          (records.items.length === 0 ? (
            <p>لا توجد مقترحات متاحة.</p>
          ) : (
            <ul>
              {records.items.map((row) => (
                <li key={row.id}>
                  <button
                    disabled={busy}
                    onClick={() => {
                      setSelected(row);
                      setOutcome("");
                      setRationale("");
                    }}
                  >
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
        <section className="panel space-y-3" aria-label="تفاصيل التحسين">
          <h2>{selected.title}</h2>
          <p className="whitespace-pre-wrap break-words">{selected.summary}</p>
          <p>
            {evidenceNames[selected.evidence.key]}:{" "}
            <bdi className="break-all">{selected.evidence.digest}</bdi>
          </p>
          {selected.outcome ? (
            <>
              <p>{outcomes[selected.outcome]}</p>
              <p className="whitespace-pre-wrap break-words">{selected.rationale}</p>
            </>
          ) : (
            <form
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault();
                if (!Object.hasOwn(outcomes, outcome) || !rationale.trim()) return;
                void run(async (signal) => {
                  const result = await founderPost(
                    `${path}/${selected.id}/evaluation`,
                    signal,
                    { outcome, rationale },
                    proposal,
                  );
                  if (result.id !== selected.id || result.outcome !== outcome)
                    throw new Error("Evaluation mismatch");
                  if (!signal.aborted) {
                    setSelected(result);
                    setRecords(null);
                    setOutcome("");
                    setRationale("");
                  }
                });
              }}
            >
              <label className="block">
                نتيجة التقييم
                <select
                  required
                  disabled={busy}
                  value={outcome}
                  onChange={(e) => setOutcome(e.target.value)}
                >
                  <option value="">اختر النتيجة</option>
                  {Object.entries(outcomes).map(([key, label]) => (
                    <option key={key} value={key}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                مبرر التقييم
                <textarea
                  required
                  maxLength={4000}
                  disabled={busy}
                  value={rationale}
                  onChange={(e) => setRationale(e.target.value)}
                />
              </label>
              <button type="submit" disabled={busy || !outcome || !rationale.trim()}>
                تسجيل التقييم
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
