import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, inject, it, vi } from "vitest";
import { App } from "../app/App";
import { createFixture } from "../features/analysis/fixture";

function open(path: string) {
  const original = globalThis.fetch;
  const base = inject("historyApiUrl");
  let token = "synthetic-engineering-founder";
  const fetch = vi.fn((url: string, options: RequestInit) => {
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    return original(new URL(url, base), { ...options, headers });
  });
  vi.stubGlobal("fetch", fetch);
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return {
    fetch,
    deny: () => {
      token = "synthetic-support-test";
    },
  };
}

it("reveals exactly eleven original sections only after actual founder verification", async () => {
  const { fetch, deny } = open("/founder");
  expect(fetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("list")).not.toBeInTheDocument();
  const button = screen.getByRole("button", { name: "التحقق من وصول المؤسس" });
  fireEvent.click(button);
  expect(await screen.findByRole("link", { name: "مركز العمليات" })).toBeVisible();
  expect(screen.getAllByRole("listitem")).toHaveLength(11);
  deny();
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByRole("list")).not.toBeInTheDocument();
});

it("shows real product response counts, and removes them on access denial", async () => {
  const response = await fetch(new URL("/api/v1/analysis", inject("historyApiUrl")), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(createFixture("PRODUCT-USDT", "1h")),
  });
  expect(response.status).toBe(200);
  const { deny } = open("/founder/product-intelligence");
  const button = screen.getByRole("button", { name: "تحميل نشاط الوظائف" });
  fireEvent.click(button);
  const label = await screen.findByText("التحليل التجريبي", { selector: "dt" });
  expect(Number(label.nextElementSibling?.textContent)).toBeGreaterThan(0);
  deny();
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(
    screen.queryByText("التحليل التجريبي", { selector: "dt" }),
  ).not.toBeInTheDocument();
});

it("renders a real service 503 without counting it as a confirmed incident", async () => {
  const response = await fetch(new URL("/api/v1/analysis", inject("historyApiUrl")), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ pair: "NO-LIVE", timeframe: "1h" }),
  });
  expect(response.status).toBe(503);
  const { deny } = open("/founder/mission-control");
  const button = screen.getByRole("button", { name: "تحميل الملاحظات" });
  fireEvent.click(button);
  expect(
    (await screen.findAllByText("POST /api/v1/analysis · 503")).length,
  ).toBeGreaterThan(0);
  expect(screen.getByText(/ليست حوادث مؤكّدة/)).toBeVisible();
  deny();
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText("POST /api/v1/analysis · 503")).not.toBeInTheDocument();
});

it("shows the real middleware duration distribution in Mission Control", async () => {
  const { deny } = open("/founder/mission-control");
  const button = screen.getByRole("button", { name: "تحميل توزيع الزمن" });
  fireEvent.click(button);
  expect(await screen.findByText("≤ 10")).toBeVisible();
  expect(screen.getByText("> 1000")).toBeVisible();
  deny();
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(screen.queryByText("≤ 10")).not.toBeInTheDocument();
});

it("loads bundled synthetic replay evidence only through the founder route", async () => {
  const { deny } = open("/founder/research-lab");
  const button = screen.getByRole("button", { name: "تحميل دليل الإعادة" });
  fireEvent.click(button);
  expect(await screen.findByRole("heading", { name: "نافذة متحركة" })).toBeVisible();
  expect(screen.getByRole("heading", { name: "نافذة متسعة" })).toBeVisible();
  deny();
  fireEvent.click(button);
  expect(await screen.findByRole("alert")).toHaveTextContent("جلسة المؤسس");
  expect(
    screen.queryByRole("heading", { name: "نافذة متحركة" }),
  ).not.toBeInTheDocument();
});
