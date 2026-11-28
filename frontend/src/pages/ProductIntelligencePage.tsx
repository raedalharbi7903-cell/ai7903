import { useFounderRead } from "../services/founderRead";

const labels = {
  demo_analysis: "التحليل التجريبي",
  saved_analysis: "سجل التحليل",
  watchlist: "قائمة المتابعة",
  subscription: "الاشتراك والفوترة",
  support: "الدعم",
};
type Feature = keyof typeof labels;
const features = Object.keys(labels) as Feature[];
function parse(value: unknown): Record<Feature, number> {
  const response = value as Record<string, unknown> | null;
  if (
    response?.contract_version !== "1.0" ||
    response.scope !== "instance_successful_api_responses" ||
    !response.counts ||
    typeof response.counts !== "object"
  )
    throw new Error("Invalid feature activity");
  const counts = response.counts as Record<string, unknown>;
  return Object.fromEntries(
    features.map((feature) => {
      const count = counts[feature];
      if (typeof count !== "number" || !Number.isSafeInteger(count) || count < 0)
        throw new Error("Invalid feature count");
      return [feature, count];
    }),
  ) as Record<Feature, number>;
}

export function ProductIntelligencePage() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/product-intelligence/feature-activity",
    parse,
  );
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مؤشرات المنتج</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="feature-activity">
        <h2 id="feature-activity">نشاط الوظائف</h2>
        <p>
          عدد الاستجابات الناجحة لمسارات مختارة في نسخة التطبيق الحالية فقط. لا يمثل عدد
          العملاء أو الاحتفاظ بهم أو استخدام المنصة بالكامل.
        </p>
        <button disabled={busy} onClick={() => void load()}>
          تحميل نشاط الوظائف
        </button>
        {busy && <p role="status">جارٍ التحميل…</p>}
        {error && <p role="alert">{error}</p>}
        {data &&
          (features.every((feature) => data[feature] === 0) ? (
            <p role="status">لا يوجد نشاط مرصود في هذه النسخة.</p>
          ) : (
            <dl>
              {features.map((feature) => (
                <div className="flex justify-between gap-3" key={feature}>
                  <dt>{labels[feature]}</dt>
                  <dd>{data[feature]}</dd>
                </div>
              ))}
            </dl>
          ))}
      </section>
    </div>
  );
}
