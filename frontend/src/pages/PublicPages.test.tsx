import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App } from "../app/App";
import { ar } from "../i18n/ar";
import { helpTopics, selectHelpTopic } from "./helpTopicCatalog";

describe("public Arabic guidance", () => {
  it.each([
    ["/welcome", "فهم منظم للتحليل الفني، مع حدود واضحة."],
    ["/product", "منهج التحليل وحدوده"],
    ["/help", "دليل استخدام النسخة التجريبية"],
  ])(
    "renders %s without automatic requests or invented live service",
    (route, title) => {
      const fetch = vi.fn();
      vi.stubGlobal("fetch", fetch);
      render(
        <MemoryRouter initialEntries={[route]}>
          <App />
        </MemoryRouter>,
      );
      expect(screen.getByRole("heading", { level: 1, name: title })).toBeVisible();
      expect(
        screen.getByRole("complementary", { name: "حدود النسخة الحالية" }),
      ).toHaveTextContent("ليست خدمة تحليل حي");
      expect(
        screen.getByRole("main").closest('[dir="rtl"]')?.getAttribute("lang"),
      ).toBe("ar");
      expect(screen.getByText(ar.designPending)).toBeVisible();
      expect(fetch).not.toHaveBeenCalled();
      expect(screen.queryByText(/169/)).not.toBeInTheDocument();
      expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    },
  );
  it("navigates to the actual existing analysis without starting it", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(
      <MemoryRouter initialEntries={["/welcome"]}>
        <App />
      </MemoryRouter>,
    );
    fireEvent.click(screen.getByRole("link", { name: "افتح التحليل التجريبي" }));
    expect(
      screen.getByRole("button", { name: "حلّل البيانات التجريبية" }),
    ).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });
  it("uses native accessible help disclosures instead of simulated support submission", () => {
    render(
      <MemoryRouter initialEntries={["/help"]}>
        <App />
      </MemoryRouter>,
    );
    const question = screen.getByText("هل توجد حسابات أو فواتير أو تذاكر دعم الآن؟");
    expect(question.closest("details")).not.toBeNull();
    expect(screen.queryByRole("button", { name: /إرسال/ })).not.toBeInTheDocument();
  });

  it.each(helpTopics)("shows only the published answer for $id", (topic) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(
      <MemoryRouter initialEntries={["/help"]}>
        <App />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByRole("combobox", { name: "اختر موضوع المساعدة" }), {
      target: { value: topic.id },
    });
    expect(screen.getByRole("status")).toHaveTextContent("إجابة من دليل الاستخدام");
    expect(screen.getByText(topic.answer, { exact: false })).toBeVisible();
    for (const other of helpTopics.filter(({ id }) => id !== topic.id)) {
      expect(screen.queryByText(other.question)).not.toBeInTheDocument();
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it("offers an explicit human support handoff without sending a message", () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(
      <MemoryRouter initialEntries={["/help"]}>
        <App />
      </MemoryRouter>,
    );
    fireEvent.change(screen.getByRole("combobox", { name: "اختر موضوع المساعدة" }), {
      target: { value: "other" },
    });
    expect(screen.getByRole("status")).toHaveTextContent("لا توجد إجابة لهذا الموضوع");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("link", { name: "الانتقال إلى تذاكر الدعم" }));
    expect(
      screen.getByRole("heading", { level: 1, name: "تذاكر الدعم" }),
    ).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  });

  it.each(["other", "constructor", "__proto__", "<script>untrusted</script>"])(
    "does not resolve any unrecognized topic key: %s",
    (value) => expect(selectHelpTopic(value)).toBeUndefined(),
  );
});
