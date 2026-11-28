import { useFounderRead } from "../services/founderRead";
import { validAwareTimestamp } from "../types/history";

const windowLabels = {
  active: "نوافذ سارية",
  scheduled: "نوافذ مجدولة",
  expired: "نوافذ منتهية",
  no_window: "سجلات دون نافذة",
  review_required: "اشتراكات تحتاج مراجعة",
};
const ledgerLabels = { applied: "أحداث مطبّقة", review_required: "أحداث تحتاج مراجعة" };

function counts(value: unknown, labels: Record<string, string>) {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid finance counts");
  const record = value as Record<string, unknown>;
  if (Object.keys(record).length !== Object.keys(labels).length)
    throw new Error("Unexpected finance fields");
  return Object.entries(labels).map(([key, label]) => {
    const count = record[key];
    if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0)
      throw new Error("Invalid finance count");
    return { label, count };
  });
}

function parse(value: unknown) {
  const record = value as Record<string, unknown> | null;
  if (
    record?.contract_version !== "1.0" ||
    record.scope !== "retained_internal_billing_records" ||
    record.commercial_metrics !== "unverified" ||
    !validAwareTimestamp(record.as_of)
  )
    throw new Error("Invalid financial overview");
  return {
    asOf: record.as_of,
    windows: counts(record.subscription_windows, windowLabels),
    ledger: counts(record.ledger_processing, ledgerLabels),
  };
}

export function FinancialCenterPage() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/financial-center/billing-overview",
    parse,
  );
  const hasRecords =
    data && [...data.windows, ...data.ledger].some(({ count }) => count > 0);
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>المركز المالي</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="billing-observation">
        <h2 id="billing-observation">حالة سجلات الفوترة الداخلية</h2>
        <p>
          هذه مؤشرات تشغيلية للسجلات الداخلية المحتفظ بها، وليست بيانات إيرادات أو
          مدفوعات فعلية أو تحققًا تجاريًا.
        </p>
        <button disabled={busy} onClick={() => void load()}>
          تحميل حالة الفوترة
        </button>
        {busy && <p role="status">جارٍ التحميل…</p>}
        {error && <p role="alert">{error}</p>}
        {data && (
          <p>
            وقت اللقطة:{" "}
            <time dateTime={data.asOf}>
              <bdi>{data.asOf}</bdi>
            </time>
          </p>
        )}
        {data && !hasRecords && <p>لا توجد سجلات داخلية محتفظ بها في هذه اللقطة.</p>}
        {data && hasRecords && (
          <>
            <h3>نوافذ الاشتراكات</h3>
            <p>
              قد يحتاج سجل إلى المراجعة مع وجود نافذة اشتراك؛ عداد المراجعة لا يُضاف إلى
              مجموع النوافذ.
            </p>
            <dl>
              {data.windows.map(({ label, count }) => (
                <div className="flex justify-between gap-3" key={label}>
                  <dt>{label}</dt>
                  <dd>{count}</dd>
                </div>
              ))}
            </dl>
            <h3>أحداث السجل</h3>
            <dl>
              {data.ledger.map(({ label, count }) => (
                <div className="flex justify-between gap-3" key={label}>
                  <dt>{label}</dt>
                  <dd>{count}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </section>
    </div>
  );
}
