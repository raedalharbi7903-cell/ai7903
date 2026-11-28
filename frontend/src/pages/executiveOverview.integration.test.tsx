import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";

it("combines measured activity with actual pending records, then removes decided work", async () => {
  const original = globalThis.fetch;
  const base = inject("historyApiUrl");
  const path = "/api/v1/founder/decisions/proposals";
  const headers = {
    Authorization: "Bearer synthetic-engineering-founder",
    Origin: "https://frontend.test",
    "Content-Type": "application/json",
  };
  const title = "بند اختبار للنظرة التنفيذية";
  const created = await original(new URL(path, base), {
    method: "POST",
    headers,
    body: JSON.stringify({
      title,
      summary: "خاص لا يعرض في الموجز",
      risk_classification: "اختبار",
    }),
  });
  expect(created.status).toBe(201);
  const { id } = (await created.json()) as { id: string };
  let authorization = headers.Authorization;
  vi.stubGlobal("fetch", (url: string, options: RequestInit) =>
    original(new URL(url, base), {
      ...options,
      headers: { Authorization: authorization },
    }),
  );
  render(
    <MemoryRouter initialEntries={["/founder/executive-overview"]}>
      <App />
    </MemoryRouter>,
  );
  const button = screen.getByRole("button", { name: "تحميل الموجز" });
  fireEvent.click(button);
  expect(await screen.findByText(`${title} — اختبار`)).toBeVisible();
  expect(screen.queryByText("خاص لا يعرض في الموجز")).not.toBeInTheDocument();
  expect(screen.getByText(/المؤشرات التجارية غير متحققة/)).toBeVisible();
  const decision = await original(new URL(`${path}/${id}/decision`, base), {
    method: "POST",
    headers,
    body: JSON.stringify({ outcome: "rejected", rationale: "قرار اختباري نهائي" }),
  });
  expect(decision.status).toBe(200);
  fireEvent.click(button);
  await screen.findByText(/المؤشرات التجارية غير متحققة/);
  expect(screen.queryByText(`${title} — اختبار`)).not.toBeInTheDocument();
  authorization = "Bearer synthetic-support-test";
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText(/المؤشرات التجارية غير متحققة/)).not.toBeInTheDocument();
});
