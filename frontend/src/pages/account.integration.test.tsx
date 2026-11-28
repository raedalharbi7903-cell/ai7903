import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";
import { parseSession } from "./AccountPage";

it("opens the account without a network call and checks the real trusted-session boundary on demand", async () => {
  const original = globalThis.fetch;
  const fetch = vi.fn((url: string, options: RequestInit) =>
    original(new URL(url, inject("historyApiUrl")), {
      ...options,
      headers: { Authorization: "Bearer synthetic-support-test" },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={["/account"]}>
      <App />
    </MemoryRouter>,
  );
  expect(fetch).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "التحقق من الجلسة" }));
  expect(await screen.findByText(/البريد الإلكتروني موثّق/)).toBeVisible();
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/account/session");
  expect(fetch.mock.calls[0][1].cache).toBe("no-store");
});

it("clears the successful state when the session is later denied", async () => {
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            contract_version: "1.0",
            email_verified: true,
            expires_at: new Date(Date.now() + 60_000).toISOString(),
          }),
        ),
      )
      .mockResolvedValueOnce(new Response("PRIVATE", { status: 401 })),
  );
  render(
    <MemoryRouter initialEntries={["/account"]}>
      <App />
    </MemoryRouter>,
  );
  const button = screen.getByRole("button", { name: "التحقق من الجلسة" });
  fireEvent.click(button);
  await screen.findByText(/البريد الإلكتروني موثّق/);
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("لا توجد جلسة موثوقة");
  expect(screen.queryByText(/PRIVATE|البريد الإلكتروني موثّق/)).not.toBeInTheDocument();
});

it.each([
  null,
  {},
  { contract_version: "1.0", email_verified: true, expires_at: "2000-01-01T00:00:00Z" },
])("rejects unverified, malformed or expired account responses", (value) =>
  expect(() => parseSession(value)).toThrow(),
);
