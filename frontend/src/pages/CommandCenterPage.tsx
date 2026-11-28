import { Link } from "react-router";
import { useFounderRead } from "../services/founderRead";

const sections = [
  ["النظرة التنفيذية", "/founder/executive-overview"],
  ["موجز الرئيس التنفيذي", null],
  ["صحة التحليل", "/founder/intelligence-health"],
  ["مركز الهندسة", "/founder/engineering"],
  ["المركز المالي", "/founder/financial-center"],
  ["مؤشرات المنتج", "/founder/product-intelligence"],
  ["مختبر الأبحاث", "/founder/research-lab"],
  ["مركز التطوير", "/founder/evolution"],
  ["مركز القرارات", "/founder/decisions"],
  ["مركز العمليات", "/founder/mission-control"],
  ["اجتماع مجلس الإدارة", "/founder/board-meetings"],
] as const;

function parse(value: unknown): true {
  const result = value as Record<string, unknown> | null;
  if (
    result?.contract_version !== "1.0" ||
    result.assurance !== "configured_founder_mfa"
  )
    throw new Error("Invalid founder assurance");
  return true;
}

export function CommandCenterPage() {
  const { data, busy, error, load } = useFounderRead(
    "/founder/command-center/access",
    parse,
  );
  return (
    <div className="space-y-6">
      <header className="hero">
        <h1>مركز القيادة</h1>
      </header>
      <section className="panel space-y-3" aria-labelledby="command-access">
        <h2 id="command-access">وصول المؤسس</h2>
        <button disabled={busy} onClick={() => void load()}>
          التحقق من وصول المؤسس
        </button>
        {busy && <p role="status">جارٍ التحقق…</p>}
        {error && <p role="alert">{error}</p>}
        {data && (
          <>
            <p>الروابط المتاحة تفتح الوظائف المنفّذة فقط، ولا تعني اكتمال القسم.</p>
            <ol className="space-y-2">
              {sections.map(([label, path]) => (
                <li key={label}>
                  {path ? (
                    <Link to={path}>{label}</Link>
                  ) : (
                    <>{label} — غير متاح في الواجهة بعد</>
                  )}
                </li>
              ))}
            </ol>
            <p>
              <Link to="/founder/support">إدارة تذاكر الدعم</Link> (خارج أقسام مركز
              القيادة)
            </p>
          </>
        )}
      </section>
    </div>
  );
}
