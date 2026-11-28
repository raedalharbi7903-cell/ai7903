import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

it("creates, lists, reads and follows up a real owner-scoped ticket over HTTP", async () => {
  const original = globalThis.fetch;
  const calls: { url: string; method: string; body?: BodyInit | null }[] = [];
  vi.stubGlobal("fetch", (url: string, options: RequestInit = {}) => {
    const headers = new Headers(options.headers);
    headers.set("Authorization", "Bearer synthetic-support-test"); // test-only verifier
    if (options.method === "POST") headers.set("Origin", "https://frontend.test");
    calls.push({ url, method: options.method ?? "GET", body: options.body });
    return original(new URL(url, inject("historyApiUrl")), { ...options, headers });
  });
  render(
    <MemoryRouter initialEntries={["/support"]}>
      <App />
    </MemoryRouter>,
  );
  expect(calls).toHaveLength(0);
  fireEvent.change(screen.getByLabelText("عنوان التذكرة"), {
    target: { value: "طلب دعم مصطنع عبر HTTP" },
  });
  fireEvent.change(screen.getByLabelText("وصف المشكلة"), {
    target: { value: "نص اختبار غير حقيقي" },
  });
  fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
  expect(await screen.findByText("حُفظت التذكرة في سجل الدعم.")).toBeVisible();
  expect(screen.getByRole("region", { name: "تفاصيل التذكرة" })).toHaveTextContent(
    "نص اختبار غير حقيقي",
  );
  fireEvent.change(screen.getByLabelText("رسالة متابعة"), {
    target: { value: "متابعة مصطنعة محفوظة فعلياً" },
  });
  fireEvent.click(screen.getByRole("button", { name: "إرسال المتابعة" }));
  expect(await screen.findByText("متابعة مصطنعة محفوظة فعلياً")).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "تحميل التذاكر" })).not.toBeDisabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "تحميل التذاكر" }));
  fireEvent.click(
    await screen.findByRole("button", { name: "طلب دعم مصطنع عبر HTTP" }),
  );
  expect(await screen.findByText("متابعة مصطنعة محفوظة فعلياً")).toBeVisible();
  expect(calls.every((call) => call.url.startsWith("/api/v1/support/tickets"))).toBe(
    true,
  );
  const writes = calls.filter((call) => call.method === "POST");
  expect(writes).toHaveLength(2);
  expect(JSON.parse(String(writes[0].body))).toEqual({
    subject: "طلب دعم مصطنع عبر HTTP",
    body: "نص اختبار غير حقيقي",
  });
  expect(JSON.parse(String(writes[1].body))).toEqual({
    body: "متابعة مصطنعة محفوظة فعلياً",
  });
});
it("ordinary application denies the exact test token and forged founder headers", async () => {
  for (const path of ["/support/tickets", "/founder/support/tickets"]) {
    const response = await fetch(new URL(`/api/v1${path}`, inject("apiUrl")), {
      headers: {
        Authorization: "Bearer synthetic-support-test",
        "X-Role": "founder",
        "X-MFA": "true",
      },
    });
    expect(response.status).toBe(401);
    expect(response.headers.get("cache-control")).toContain("no-store");
  }
});
