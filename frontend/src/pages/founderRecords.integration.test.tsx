import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

function open(path: string) {
  const original = globalThis.fetch;
  let token = "synthetic-engineering-founder";
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    if (options.method === "POST") headers.set("Origin", "https://frontend.test");
    return original(new URL(url, inject("historyApiUrl")), { ...options, headers });
  });
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return () => {
    token = "synthetic-support-test";
  };
}
function fill(name: string, value: string) {
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
}
async function click(name: string) {
  const button = screen.getByRole("button", { name });
  await waitFor(() => expect(button).not.toBeDisabled());
  fireEvent.click(button);
}

it("stores an agenda, minutes and decision through the real board API", async () => {
  const deny = open("/founder/board-meetings");
  fill("عنوان الاجتماع", "اجتماع اختبار");
  fill("جدول الأعمال", "بند عملي للاختبار");
  await click("حفظ جدول الأعمال");
  await screen.findByRole("region", { name: "تفاصيل الاجتماع" });
  fill("نص المحضر", "محضر اختبار محفوظ");
  await click("تسجيل المحضر");
  expect(await screen.findByText("محضر اختبار محفوظ", { selector: "p" })).toBeVisible();
  fill("نص القرار", "قرار اختبار لا ينفّذ");
  await click("تسجيل قرار الاجتماع");
  expect(
    await screen.findByText("قرار اختبار لا ينفّذ", { selector: "li" }),
  ).toBeVisible();
  await click("تحميل الاجتماعات");
  fireEvent.click(await screen.findByRole("button", { name: "اجتماع اختبار" }));
  expect(await screen.findByText("محضر اختبار محفوظ", { selector: "p" })).toBeVisible();
  deny();
  await click("تحميل الاجتماعات");
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText("محضر اختبار محفوظ")).not.toBeInTheDocument();
});

it("stores evidence-backed evolution evaluation and clears it after access loss", async () => {
  const deny = open("/founder/evolution");
  await click("تحميل الأدلة المتاحة");
  await screen.findByLabelText("الدليل");
  fill("الدليل", "synthetic_replay");
  fill("عنوان التحسين", "تحسين اختبار");
  fill("ملخص التحسين", "مقترح اختبار باستخدام دليل ثابت");
  await click("حفظ مقترح التحسين");
  await screen.findByRole("region", { name: "تفاصيل التحسين" });
  fill("نتيجة التقييم", "inconclusive");
  fill("مبرر التقييم", "نتيجة اختبار غير حاسمة");
  await click("تسجيل التقييم");
  expect(
    await screen.findByText("نتيجة اختبار غير حاسمة", { selector: "p" }),
  ).toBeVisible();
  await click("تحميل المقترحات");
  fireEvent.click(await screen.findByRole("button", { name: "تحسين اختبار" }));
  expect(screen.getByText("غير حاسم", { selector: "p" })).toBeVisible();
  deny();
  await click("تحميل المقترحات");
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText("نتيجة اختبار غير حاسمة")).not.toBeInTheDocument();
});

it("tracks a manual action only under an approved proposal", async () => {
  const deny = open("/founder/decisions");
  fill("العنوان", "مقترح متابعة للاختبار");
  fill("ملخص المقترح", "متابعة يدوية فقط");
  fill("تصنيف المخاطر الذي تحدده", "اصطناعي");
  await click("حفظ المقترح");
  await screen.findByLabelText("النتيجة");
  expect(screen.queryByLabelText("عنوان المتابعة")).not.toBeInTheDocument();
  fill("النتيجة", "approved");
  fill("مبرر القرار", "قبول اختبار محفوظ");
  await click("تسجيل القرار النهائي");
  await screen.findByLabelText("عنوان المتابعة");
  fill("عنوان المتابعة", "متابعة اختبار محفوظة");
  fill("تفاصيل المتابعة", "سجل يدوي");
  await click("حفظ المتابعة");
  await screen.findByLabelText("نتيجة المتابعة");
  fill("نتيجة المتابعة", "cancelled");
  fill("مبرر النتيجة", "إلغاء اختبار محفوظ");
  await click("تسجيل نتيجة المتابعة");
  expect(
    await screen.findByText(/إلغاء اختبار محفوظ/, { selector: "p" }),
  ).toBeVisible();
  deny();
  await click("تحميل المتابعات");
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText(/إلغاء اختبار محفوظ/)).not.toBeInTheDocument();
  expect(
    screen.queryByRole("region", { name: "تفاصيل المقترح" }),
  ).not.toBeInTheDocument();
});
