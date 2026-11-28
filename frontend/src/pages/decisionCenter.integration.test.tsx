import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

it("records a decision over HTTP and removes founder records on authorization loss", async () => {
  const original = globalThis.fetch;
  let token = "synthetic-engineering-founder";
  vi.stubGlobal("fetch", (url: string, options: RequestInit) => {
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    if (options.method === "POST") headers.set("Origin", "https://frontend.test");
    return original(new URL(url, inject("historyApiUrl")), { ...options, headers });
  });
  render(
    <MemoryRouter initialEntries={["/founder/decisions"]}>
      <App />
    </MemoryRouter>,
  );
  for (const [name, value] of [
    ["العنوان", "مقترح اختبار مصطنع"],
    ["ملخص المقترح", "ملخص اختبار"],
    ["تصنيف المخاطر الذي تحدده", "اختبار"],
  ])
    fireEvent.change(screen.getByLabelText(name), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "حفظ المقترح" }));
  const choice = await screen.findByLabelText("النتيجة");
  fireEvent.change(choice, { target: { value: "rejected" } });
  fireEvent.change(screen.getByLabelText("مبرر القرار"), {
    target: { value: "مبرر اختبار محفوظ" },
  });
  fireEvent.click(screen.getByRole("button", { name: "تسجيل القرار النهائي" }));
  expect(await screen.findByText("مبرر اختبار محفوظ", { selector: "p" })).toBeVisible();
  expect(screen.queryByLabelText("النتيجة")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "تحميل السجل" }));
  expect(
    await screen.findByRole("button", { name: "مقترح اختبار مصطنع" }),
  ).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "تحميل السجل" })).not.toBeDisabled(),
  );
  token = "synthetic-support-test";
  fireEvent.click(screen.getByRole("button", { name: "تحميل السجل" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText("مبرر اختبار محفوظ")).not.toBeInTheDocument();
});
