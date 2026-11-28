import { Link } from "react-router";
import { useFounderRead } from "../services/founderRead";
import { validHistoryId } from "../types/history";

function parse(value: unknown) {
  const data = value as Record<string, unknown> | null;
  if (
    data?.contract_version !== "1.0" ||
    data.activity_scope !== "application_instance" ||
    data.commercial_metrics !== "unverified" ||
    !Array.isArray(data.pending_decisions) ||
    data.pending_decisions.length > 5 ||
    typeof data.more_pending !== "boolean" ||
    !data.http ||
    typeof data.http !== "object"
  )
    throw new Error("Invalid executive overview");
  const operational = data.http as Record<string, unknown>;
  const failures = operational.responses_5xx;
  const delivered = operational.responses_2xx;
  if (
    typeof failures !== "number" ||
    !Number.isSafeInteger(failures) ||
    failures < 0 ||
    typeof delivered !== "number" ||
    !Number.isSafeInteger(delivered) ||
    delivered < 0
  )
    throw new Error("Invalid operational counts");
  const pending = data.pending_decisions.map((value: unknown) => {
    const row = value as Record<string, unknown> | null;
    if (
      !row ||
      !validHistoryId(row.id) ||
      typeof row.title !== "string" ||
      !row.title.trim() ||
      [...row.title].length > 160 ||
      typeof row.risk_classification !== "string" ||
      !row.risk_classification.trim() ||
      [...row.risk_classification].length > 80
    )
      throw new Error("Invalid pending decision");
    return { id: row.id, title: row.title, risk: row.risk_classification };
  });
  return { pending, failures, delivered, more: data.more_pending };
}

export function ExecutiveOverviewPage() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/executive-overview",
    parse,
  );
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>النظرة التنفيذية</h1>
      </header>
      <section className="panel space-y-3">
        <h2>موجز تشغيلي للمؤسس</h2>
        <button disabled={busy} onClick={() => void load()}>
          تحميل الموجز
        </button>
        {busy && <p role="status">جارٍ التحميل…</p>}
        {error && <p role="alert">{error}</p>}
        {data && (
          <>
            <p>
              المؤشرات التشغيلية تخص نسخة التطبيق الحالية فقط. المؤشرات التجارية غير
              متحققة.
            </p>
            <dl>
              <div>
                <dt>استجابات ناجحة</dt>
                <dd>{data.delivered}</dd>
              </div>
              <div>
                <dt>استجابات خطأ الخادم</dt>
                <dd>{data.failures}</dd>
              </div>
            </dl>
            <h3>قرارات بانتظار المؤسس</h3>
            {data.pending.length === 0 ? (
              <p>لا توجد مقترحات متاحة بانتظار قرار.</p>
            ) : (
              <ul>
                {data.pending.map((item) => (
                  <li key={item.id} className="break-words">
                    {item.title} — {item.risk}
                  </li>
                ))}
              </ul>
            )}
            {data.more && <p>توجد مقترحات أخرى في سجل القرارات.</p>}
            <p>
              <Link to="/founder/decisions">فتح مركز القرارات</Link>
            </p>
            <p>
              <Link to="/founder/mission-control">فتح مركز العمليات</Link>
            </p>
          </>
        )}
      </section>
    </div>
  );
}
