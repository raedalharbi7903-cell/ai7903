import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";
import { RecoveryPanel } from "./RecoveryPanel";

it("retrieves the bundled receipt from the real founder API and clears it on denial", async () => {
  const base = inject("historyApiUrl");
  const original = globalThis.fetch;
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) =>
    original(new URL(url, base), {
      ...options,
      headers: { Authorization: `Bearer ${token}` },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/founder/mission-control"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  const button = screen.getByRole("button", { name: "تحميل دليل الاستعادة" });
  fireEvent.click(button);
  const evidence = await screen.findByRole("link", { name: "تشغيل التحقق على GitHub" });
  expect(evidence.getAttribute("href")).toBe(
    "https://github.com/raedalharbi7903-cell/ai7903/actions/runs/46190048012/job/141118545772",
  );
  expect(screen.getByText(/في الإنتاج غير متحققة/)).toBeVisible();
  expect(screen.getByText("2dd685f66b32c988179f32116b874d846e46a6a2")).toBeVisible();
  token = "synthetic-support-test";
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("يتطلب العرض جلسة المؤسس");
  expect(evidence).not.toBeInTheDocument();
});

it("does not equate missing historical evidence with successful recovery", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            contract_version: "1.0",
            production_backup_health: "unverified",
            receipt: null,
          }),
        ),
    ),
  );
  render(<RecoveryPanel />);
  fireEvent.click(screen.getByRole("button", { name: "تحميل دليل الاستعادة" }));
  expect(await screen.findByText("لا يتوفر دليل استعادة محلي موثّق.")).toBeVisible();
  expect(screen.queryByText(/نجحت استعادة/)).not.toBeInTheDocument();
});
