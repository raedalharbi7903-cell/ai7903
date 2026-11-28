import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

it("manages an actual ticket through the founder MFA API and clears data on denial", async () => {
  const base = inject("historyApiUrl");
  const original = globalThis.fetch;
  const created = await original(new URL("/api/v1/support/tickets", base), {
    method: "POST",
    headers: {
      Authorization: "Bearer synthetic-support-test",
      Origin: "https://frontend.test",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ subject: "اختبار إدارة المؤسس", body: "رسالة خاصة مصطنعة" }),
  });
  expect(created.status).toBe(201);
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) => {
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    headers.set("Origin", "https://frontend.test");
    return original(new URL(url, base), { ...options, headers });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/founder/support"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "حفظ التذكرة" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "تحميل التذاكر" }));
  fireEvent.click(await screen.findByRole("button", { name: "اختبار إدارة المؤسس" }));
  expect(await screen.findByText("رسالة خاصة مصطنعة")).toBeVisible();
  fireEvent.change(screen.getByLabelText("رسالة متابعة"), {
    target: { value: "رد مؤسس مصطنع" },
  });
  fireEvent.click(screen.getByRole("button", { name: "إرسال المتابعة" }));
  expect(await screen.findByText("رد مؤسس مصطنع")).toBeVisible();
  async function clickEnabled(name: string) {
    const button = await screen.findByRole("button", { name });
    await waitFor(() => expect(button).not.toBeDisabled());
    fireEvent.click(button);
  }
  await clickEnabled("إغلاق التذكرة");
  await clickEnabled("إعادة فتح التذكرة");
  expect(await screen.findByRole("button", { name: "إغلاق التذكرة" })).toBeVisible();
  token = "synthetic-support-test";
  await clickEnabled("تحديث التذكرة");
  expect(await screen.findByRole("alert")).toHaveTextContent("لا تملك صلاحية");
  expect(screen.queryByText("رسالة خاصة مصطنعة")).not.toBeInTheDocument();
  expect(
    fetch.mock.calls.every(([url]) =>
      url.startsWith("/api/v1/founder/support/tickets"),
    ),
  ).toBe(true);
});
