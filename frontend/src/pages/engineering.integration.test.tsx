import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

it("checks actual database connectivity behind the real founder MFA boundary", async () => {
  const original = globalThis.fetch;
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) =>
    original(new URL(url, inject("historyApiUrl")), {
      ...options,
      headers: { Authorization: `Bearer ${token}`, "X-Role": "founder" },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/founder/engineering"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  const check = screen.getByRole("button", { name: "فحص الاتصال الآن" });
  fireEvent.click(check);
  expect(await screen.findByText("اتصال قاعدة البيانات متاح.")).toBeVisible();
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/founder/engineering/status");
  const activity = screen.getByRole("button", { name: "تحميل عدادات الطلبات" });
  fireEvent.click(activity);
  expect(await screen.findByText("استجابات 2xx")).toBeVisible();
  expect(fetch.mock.calls[1][0]).toBe("/api/v1/founder/engineering/http-activity");
  token = "synthetic-support-test";
  fireEvent.click(check);
  expect(await screen.findByRole("alert")).toHaveTextContent("يتطلب الفحص حساب المؤسس");
  expect(screen.queryByText("اتصال قاعدة البيانات متاح.")).not.toBeInTheDocument();
  expect(screen.queryByText("استجابات 2xx")).not.toBeInTheDocument();
});
