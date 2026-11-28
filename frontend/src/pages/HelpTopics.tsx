import { useState } from "react";
import { Link } from "react-router";
import { helpTopics, selectHelpTopic } from "./helpTopicCatalog";

export function HelpTopics() {
  const [selection, setSelection] = useState("");
  const topic = selectHelpTopic(selection);
  const visibleTopics = selection === "" ? helpTopics : topic ? [topic] : [];

  return (
    <section className="panel space-y-4" aria-labelledby="help-questions">
      <h2 id="help-questions">أسئلة الاستخدام</h2>
      <label className="block">
        اختر موضوع المساعدة
        <select
          className="block w-full"
          value={selection}
          onChange={(event) => setSelection(event.target.value)}
        >
          <option value="">جميع الأسئلة</option>
          {helpTopics.map(({ id, label }) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
          <option value="other">موضوع آخر</option>
        </select>
      </label>
      <p role="status">
        {topic
          ? "إجابة من دليل الاستخدام."
          : selection
            ? "لا توجد إجابة لهذا الموضوع في دليل الاستخدام."
            : "اعرض جميع الأسئلة أو اختر موضوعاً."}
      </p>
      {visibleTopics.map(({ id, question, answer }) => (
        <details key={id} open={id === selection}>
          <summary>{question}</summary>
          <p>
            {answer}
            {id === "service-availability" && (
              <>
                {" "}
                يمكنك فتح<Link to="/support"> تذاكر الدعم </Link>، دون وعد بتفعيل خدمة
                خارجية.
              </>
            )}
          </p>
        </details>
      ))}
      <p>
        إن لم تجد إجابة، يمكنك <Link to="/support">الانتقال إلى تذاكر الدعم</Link>. فتح
        الصفحة لا يرسل تذكرة.
      </p>
      <p>
        <Link to="/">العودة إلى مساحة التحليل</Link>
      </p>
    </section>
  );
}
