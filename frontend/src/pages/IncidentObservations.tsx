import { useFounderRead } from "../services/founderRead";
import { validAwareTimestamp } from "../types/history";
import { formatUtcTimestamp } from "../i18n/ar";

interface Observation {
  observed_at: string;
  method: string;
  route_template: string;
  status: number;
}
function parse(value: unknown) {
  const response = value as Record<string, unknown> | null;
  if (
    response?.contract_version !== "1.0" ||
    response.scope !== "application_instance_http_5xx" ||
    response.interpretation !== "observations_not_confirmed_incidents" ||
    response.retained_limit !== 20 ||
    typeof response.evicted_count !== "number" ||
    !Number.isSafeInteger(response.evicted_count) ||
    response.evicted_count < 0 ||
    !Array.isArray(response.observations) ||
    response.observations.length > 20
  )
    throw new Error("Invalid observation response");
  const observations = response.observations.map((row: unknown): Observation => {
    const event = row as Record<string, unknown> | null;
    if (
      !event ||
      !validAwareTimestamp(event.observed_at) ||
      typeof event.method !== "string" ||
      !/^[A-Z]{3,7}$/.test(event.method) ||
      typeof event.route_template !== "string" ||
      event.route_template.length > 256 ||
      typeof event.status !== "number" ||
      !Number.isInteger(event.status) ||
      event.status < 500 ||
      event.status > 599
    )
      throw new Error("Invalid observation");
    return {
      observed_at: event.observed_at,
      method: event.method,
      route_template: event.route_template,
      status: event.status,
    };
  });
  return { observations, evicted: response.evicted_count };
}

export function IncidentObservations() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/mission-control/incident-observations",
    parse,
  );
  return (
    <section className="panel space-y-3" aria-labelledby="incident-observations">
      <h2 id="incident-observations">ملاحظات أخطاء الخادم</h2>
      <p>
        آخر الاستجابات 5xx المرصودة في نسخة التطبيق الحالية. ليست حوادث مؤكّدة أو
        تنبيهات، وتُفقد عند إعادة التشغيل.
      </p>
      <button disabled={busy} onClick={() => void load()}>
        تحميل الملاحظات
      </button>
      {busy && <p role="status">جارٍ التحميل…</p>}
      {error && <p role="alert">{error}</p>}
      {data && (
        <>
          {data.observations.length === 0 && <p>لا توجد ملاحظات محتفظ بها.</p>}
          {data.evicted > 0 && <p>أُزيلت {data.evicted} ملاحظة أقدم من الذاكرة.</p>}
          <ol className="space-y-2">
            {data.observations.map((row, index) => (
              <li key={`${row.observed_at}-${index}`}>
                <time dateTime={row.observed_at}>
                  {formatUtcTimestamp(row.observed_at)}
                </time>{" "}
                <bdi className="break-all">
                  {row.method} {row.route_template} · {row.status}
                </bdi>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  );
}
