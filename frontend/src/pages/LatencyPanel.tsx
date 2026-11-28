import { useFounderRead } from "../services/founderRead";

const bounds = [10, 50, 100, 250, 500, 1000];
function parse(value: unknown): number[] {
  const data = value as Record<string, unknown> | null;
  if (
    data?.contract_version !== "1.0" ||
    data.scope !== "instance_http_middleware_duration" ||
    !Array.isArray(data.upper_bounds_ms) ||
    data.upper_bounds_ms.length !== bounds.length ||
    data.upper_bounds_ms.some((bound, index) => bound !== bounds[index]) ||
    !Array.isArray(data.bucket_counts) ||
    data.bucket_counts.length !== bounds.length + 1 ||
    data.bucket_counts.some((count) => !Number.isSafeInteger(count) || count < 0)
  )
    throw new Error("Invalid latency evidence");
  return data.bucket_counts;
}

export function LatencyPanel() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/mission-control/latency",
    parse,
  );
  return (
    <section className="panel space-y-3" aria-labelledby="latency-observations">
      <h2 id="latency-observations">زمن معالجة الطلبات</h2>
      <p>
        توزيع مدة المعالجة المرصودة داخل التطبيق بالمللي ثانية. لا يقيس زمن العميل ولا
        يثبت تحقيق هدف أداء إنتاجي.
      </p>
      <button disabled={busy} onClick={() => void load()}>
        تحميل توزيع الزمن
      </button>
      {busy && <p role="status">جارٍ التحميل…</p>}
      {error && <p role="alert">{error}</p>}
      {data && (
        <dl>
          {data.map((count, index) => {
            const label =
              index === 0
                ? "≤ 10"
                : index === bounds.length
                  ? "> 1000"
                  : `> ${bounds[index - 1]} – ≤ ${bounds[index]}`;
            return (
              <div className="flex justify-between gap-3" key={label}>
                <dt>
                  <bdi>{label}</bdi>
                </dt>
                <dd>{count}</dd>
              </div>
            );
          })}
        </dl>
      )}
    </section>
  );
}
