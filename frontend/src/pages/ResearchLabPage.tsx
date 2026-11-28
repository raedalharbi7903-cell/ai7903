import { useFounderRead } from "../services/founderRead";
import { validAwareTimestamp } from "../types/history";

const digest = /^[0-9a-f]{64}$/;
function parse(value: unknown) {
  const response = value as Record<string, unknown> | null;
  if (response?.contract_version !== "1.0" || response.calibration !== "uncalibrated")
    throw new Error("Invalid replay response");
  if (response.evidence === null) return { evidence: null };
  const data = response.evidence as Record<string, unknown> | undefined;
  if (
    data?.scope !== "offline_synthetic_fixed_parameter_replay" ||
    data.dataset_id !== "synthetic-research-replay" ||
    typeof data.source_sha256 !== "string" ||
    !digest.test(data.source_sha256) ||
    !Array.isArray(data.runs) ||
    data.runs.length !== 2
  )
    throw new Error("Invalid replay evidence");
  const sha = data.source_sha256;
  const runs = data.runs.map((value: unknown) => {
    const run = value as Record<string, unknown> | null;
    if (
      !run ||
      (run.window !== "expanding" && run.window !== "rolling") ||
      !Array.isArray(run.folds) ||
      run.folds.length < 1 ||
      run.folds.length > 10
    )
      throw new Error("Invalid replay run");
    const folds = run.folds.map((value: unknown) => {
      const row = value as Record<string, unknown> | null;
      if (
        !row ||
        !validAwareTimestamp(row.first_decision) ||
        !validAwareTimestamp(row.last_outcome) ||
        Date.parse(row.first_decision) >= Date.parse(row.last_outcome) ||
        typeof row.primary_sha256 !== "string" ||
        !digest.test(row.primary_sha256) ||
        typeof row.validation_pass !== "number" ||
        !Number.isSafeInteger(row.validation_pass) ||
        row.validation_pass < 0 ||
        typeof row.validation_nonpass !== "number" ||
        !Number.isSafeInteger(row.validation_nonpass) ||
        row.validation_nonpass < 0
      )
        throw new Error("Invalid replay fold");
      return {
        first: row.first_decision,
        last: row.last_outcome,
        pass: row.validation_pass,
        nonpass: row.validation_nonpass,
      };
    });
    return { window: run.window, folds };
  });
  if (new Set(runs.map((run) => run.window)).size !== 2)
    throw new Error("Duplicate replay window");
  return { evidence: { sha, runs } };
}

export function ResearchLabPage() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/research-lab/replay",
    parse,
  );
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مختبر الأبحاث</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="research-replay">
        <h2 id="research-replay">إعادة تشغيل اصطناعية موثّقة</h2>
        <p>
          دليل لسيناريو ثابت على بيانات اصطناعية. لا تدريب أو معايرة أو قياس للعوائد،
          ولا تشغيل للتحليل من هذه الصفحة.
        </p>
        <button disabled={busy} onClick={() => void load()}>
          تحميل دليل الإعادة
        </button>
        {busy && <p role="status">جارٍ التحميل…</p>}
        {error && <p role="alert">{error}</p>}
        {data && !data.evidence && <p>لا يتوفر دليل صالح في هذه النسخة.</p>}
        {data?.evidence && (
          <>
            <p>
              بصمة تقرير المصدر: <bdi className="break-all">{data.evidence.sha}</bdi>
            </p>
            {data.evidence.runs.map((run) => (
              <div key={run.window}>
                <h3>{run.window === "rolling" ? "نافذة متحركة" : "نافذة متسعة"}</h3>
                <ol>
                  {run.folds.map((fold) => (
                    <li key={fold.first}>
                      <bdi>
                        {fold.first} → {fold.last}
                      </bdi>
                      ؛ اجتاز التحقق: {fold.pass}؛ لم يجتز: {fold.nonpass}.
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </>
        )}
      </section>
    </div>
  );
}
