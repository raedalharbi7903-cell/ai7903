import { useFounderRead } from "../services/founderRead";

interface Receipt {
  source_commit: string;
  workflow_run: number;
  workflow_job: number;
  completed_at: string;
  integration_tests_passed: number;
}

function positiveInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value))
    throw new Error("Invalid recovery evidence");
  return value as Record<string, unknown>;
}

function parseReceipt(value: unknown): { receipt: Receipt | null } {
  const result = object(value);
  if (
    result.contract_version !== "1.0" ||
    result.production_backup_health !== "unverified"
  )
    throw new Error("Invalid recovery evidence scope");
  if (result.receipt === null) return { receipt: null };
  const receipt = object(result.receipt);
  if (
    receipt.scope !== "disposable_postgresql_ci" ||
    typeof receipt.source_commit !== "string" ||
    !/^[0-9a-f]{40}$/.test(receipt.source_commit) ||
    !positiveInteger(receipt.workflow_run) ||
    !positiveInteger(receipt.workflow_job) ||
    typeof receipt.completed_at !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(
      receipt.completed_at,
    ) ||
    !Number.isFinite(Date.parse(receipt.completed_at)) ||
    !positiveInteger(receipt.integration_tests_passed) ||
    receipt.backup_restore !== "pass" ||
    receipt.migration_restore !== "pass"
  )
    throw new Error("Invalid recovery receipt");
  return {
    receipt: {
      source_commit: receipt.source_commit,
      workflow_run: receipt.workflow_run,
      workflow_job: receipt.workflow_job,
      completed_at: receipt.completed_at,
      integration_tests_passed: receipt.integration_tests_passed,
    },
  };
}

export function RecoveryPanel() {
  const {
    data: evidence,
    busy: loading,
    error,
    load,
  } = useFounderRead("/founder/mission-control/recovery", parseReceipt);

  return (
    <section className="panel space-y-3" aria-labelledby="recovery-evidence">
      <h2 id="recovery-evidence">دليل النسخ الاحتياطي والاستعادة</h2>
      <p>
        حالة النسخ الاحتياطي في الإنتاج غير متحققة. الدليل أدناه خاص بقاعدة اختبار
        مؤقتة.
      </p>
      <button disabled={loading} onClick={() => void load()}>
        تحميل دليل الاستعادة
      </button>
      {loading && <p role="status">جارٍ التحميل…</p>}
      {error && <p role="alert">{error}</p>}
      {evidence && !evidence.receipt && (
        <p role="status">لا يتوفر دليل استعادة محلي موثّق.</p>
      )}
      {evidence?.receipt && (
        <>
          <p role="status">نجحت استعادة النسخة والترحيلات في اختبار سابق.</p>
          <dl>
            <dt>معرّف نسخة المصدر</dt>
            <dd className="break-all" dir="ltr">
              {evidence.receipt.source_commit}
            </dd>
            <dt>وقت اكتمال التحقق (UTC)</dt>
            <dd dir="ltr">
              <time dateTime={evidence.receipt.completed_at}>
                {evidence.receipt.completed_at}
              </time>
            </dd>
            <dt>اختبارات التكامل الناجحة</dt>
            <dd>{evidence.receipt.integration_tests_passed}</dd>
          </dl>
          <a
            href={`https://github.com/raedalharbi7903-cell/ai7903/actions/runs/${evidence.receipt.workflow_run}/job/${evidence.receipt.workflow_job}`}
          >
            تشغيل التحقق على GitHub
          </a>
        </>
      )}
    </section>
  );
}
