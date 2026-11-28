import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";
import { FinancialCenterPage } from "./FinancialCenterPage";

it("loads actual internal billing counters and clears them on founder denial", async () => {
  const original = globalThis.fetch;
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) =>
    original(new URL(url, inject("historyApiUrl")), {
      ...options,
      headers: { Authorization: `Bearer ${token}` },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/founder/financial-center"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  const button = screen.getByRole("button", { name: "تحميل حالة الفوترة" });
  fireEvent.click(button);
  const row = await screen.findByText("أحداث مطبّقة");
  expect(Number(row.nextElementSibling?.textContent)).toBeGreaterThan(0);
  expect(screen.getByText(/ليست بيانات إيرادات/)).toBeVisible();
  token = "synthetic-support-test";
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(row).not.toBeInTheDocument();
});

it("renders an empty internal snapshot without implying live billing", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({
        contract_version: "1.0",
        scope: "retained_internal_billing_records",
        commercial_metrics: "unverified",
        as_of: "2026-11-29T00:00:00Z",
        subscription_windows: {
          active: 0,
          scheduled: 0,
          expired: 0,
          no_window: 0,
          review_required: 0,
        },
        ledger_processing: { applied: 0, review_required: 0 },
      }),
    ),
  );
  render(<FinancialCenterPage />);
  fireEvent.click(screen.getByRole("button", { name: "تحميل حالة الفوترة" }));
  expect(await screen.findByText(/لا توجد سجلات داخلية محتفظ بها/)).toBeVisible();
  expect(screen.queryByText("نوافذ سارية")).not.toBeInTheDocument();
});
