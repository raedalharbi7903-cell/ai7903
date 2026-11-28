import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";
import { createFixture } from "../features/analysis/fixture";

it("shows actual demo validation activity, then clears it when founder access is lost", async () => {
  const original = globalThis.fetch;
  const base = inject("historyApiUrl");
  const analysis = await original(new URL("/api/v1/analysis", base), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(createFixture("INTELLIGENCE-TEST", "1h")),
  });
  expect(analysis.status).toBe(200);
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) =>
    original(new URL(url, base), {
      ...options,
      headers: { Authorization: `Bearer ${token}` },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/founder/intelligence-health"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  const button = screen.getByRole("button", { name: "تحميل مؤشرات التحقق" });
  fireEvent.click(button);
  expect(await screen.findByText("لم يجتز التحقق")).toBeVisible();
  expect(screen.getByText(/الثقة غير معايرة/)).toBeVisible();
  token = "synthetic-support-test";
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("يتطلب العرض جلسة المؤسس");
  expect(screen.queryByText("لم يجتز التحقق")).not.toBeInTheDocument();
});
