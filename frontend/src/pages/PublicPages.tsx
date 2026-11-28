import { Link } from "react-router";
import { HelpTopics } from "./HelpTopics";

function AvailabilityNotice() {
  return (
    <aside className="demo-notice" aria-label="حدود النسخة الحالية">
      <strong>نسخة هندسية تجريبية — ليست خدمة تحليل حي.</strong>
      <p>
        البيانات المعروضة مصطنعة وموسومة بوضوح. لم تُفعّل بعد بيانات السوق المرخّصة أو
        حسابات العملاء أو الاشتراكات المدفوعة. لا تُدخل أسراراً أو بيانات شخصية في مساحة
        التحليل.
      </p>
    </aside>
  );
}

export function WelcomePage() {
  return (
    <div>
      <header className="hero">
        <p className="eyebrow">تعريف المنصة</p>
        <h1>فهم منظم للتحليل الفني، مع حدود واضحة.</h1>
        <p>
          منصة تحليل فني عربية موجهة أولاً للعملات المشفرة في السوق الفوري. الهدف هو عرض
          الأدلة والتعارض والمخاطر، لا تنفيذ الصفقات أو ضمان العائد.
        </p>
      </header>
      <AvailabilityNotice />
      <section className="panel my-6" aria-labelledby="current-workflow">
        <h2 id="current-workflow">ما يمكنك تجربته الآن</h2>
        <p>
          شغّل تحليلاً حتمياً عند الطلب على بيانات مصطنعة، ثم راجع القرار النهائي
          والتحقق وجودة البيانات ومراجع الأدلة والشرح العربي الحتمي.
        </p>
        <p>
          <Link to="/">افتح التحليل التجريبي</Link>
        </p>
        <p>
          <Link to="/product">اقرأ منهج التحليل وحدوده</Link>
        </p>
      </section>
      <section className="panel" aria-labelledby="no-autonomy">
        <h2 id="no-autonomy">أنت من يطلب التحليل</h2>
        <p>
          لا يوجد تنفيذ تداول، أو مسح تلقائي لفرص العملاء، أو تنبيهات تداول استباقية، أو
          محادثة ذكاء اصطناعي عامة. النتائج ليست وعداً بالربح.
        </p>
      </section>
    </div>
  );
}

export function ProductPage() {
  return (
    <div>
      <header className="hero">
        <h1>منهج التحليل وحدوده</h1>
        <p>القرار الحتمي أولاً؛ الشرح لا يتجاوز ضوابط السلامة.</p>
      </header>
      <AvailabilityNotice />
      <section className="panel my-6" aria-labelledby="analysis-flow">
        <h2 id="analysis-flow">كيف تُقرأ النتيجة؟</h2>
        <ol className="list-decimal ps-6 space-y-3">
          <li>ابدأ بمصدر البيانات ووسمها ووقت التحليل وجودتها.</li>
          <li>راجع سياق السوق والأدلة المؤيدة والمتعارضة وتوافق الأطر الزمنية.</li>
          <li>اقرأ القرار النهائي مع حالة التحقق؛ لا تتجاهل الرفض أو نقص البيانات.</li>
          <li>راجع سيناريو المخاطر فقط عندما يسمح التحقق النهائي بعرضه.</li>
          <li>اقرأ حدود الثقة والشرح دون تفسيرها كضمان للنتيجة.</li>
        </ol>
      </section>
      <section className="panel my-6" aria-labelledby="confidence-boundaries">
        <h2 id="confidence-boundaries">الثقة ليست احتمال ربح</h2>
        <p>
          الثقة الحالية وصف لجودة التحليل، وليست نسبة نجاح مثبتة تجريبياً. الاختبارات
          المصطنعة تتحقق من سلوك البرنامج، ولا تثبت ربحية المنهج على بيانات سوق حقيقية
          أو صلاحية تجارية.
        </p>
      </section>
      <section className="panel" aria-labelledby="explanation-boundaries">
        <h2 id="explanation-boundaries">الشرح لا يصنع دليلاً</h2>
        <p>
          الشرح العربي المتاح حالياً حتمي، وليس مولداً بواسطة نموذج خارجي. لا يغيّر
          القرار أو التصويت أو المخاطر، ولا يخترع أسعاراً. مزوّد الذكاء الاصطناعي
          الخارجي وحقوق بيانات السوق لم يُعتمدا بعد.
        </p>
        <p>
          البيع في النتيجة اتجاه تحليلي للسوق الفوري؛ ليس أمراً لفتح مركز بيع على
          المكشوف أو تنفيذ صفقة.
        </p>
        <Link to="/help">انتقل إلى دليل الاستخدام</Link>
      </section>
    </div>
  );
}

export function HelpPage() {
  return (
    <div>
      <header className="hero">
        <h1>دليل استخدام النسخة التجريبية</h1>
        <p>إرشادات للوظائف المتاحة فعلياً، لا وعود بوظائف غير مفعّلة.</p>
      </header>
      <AvailabilityNotice />
      <section className="panel my-6" aria-labelledby="start-demo">
        <h2 id="start-demo">بدء تحليل تجريبي</h2>
        <ol className="list-decimal ps-6 space-y-3">
          <li>افتح مساحة التحليل التجريبي وأدخل رمز الزوج.</li>
          <li>اختر الإطار الزمني المتاح في النموذج.</li>
          <li>اضغط زر التحليل صراحةً؛ لا يبدأ التحليل عند فتح الصفحة.</li>
          <li>انتظر انتهاء الطلب، ثم راجع التحقق والتحذيرات قبل أي تفسير.</li>
        </ol>
        <p>
          تغيير رمز الزوج لا يجلب أسعاراً حية؛ البيانات في هذه النسخة مصطنعة. لا تحاول
          تفسيرها كحالة سوق فعلية.
        </p>
      </section>
      <HelpTopics />
    </div>
  );
}
