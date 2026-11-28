import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { expect, it, vi } from "vitest";
import { App } from "../app/App";
import { supportDetail, supportPage, supportTicket } from "../test/support";
function show() {
  return render(
    <MemoryRouter initialEntries={["/support"]}>
      <App />
    </MemoryRouter>,
  );
}
function fill() {
  fireEvent.change(screen.getByLabelText("عنوان التذكرة"), {
    target: { value: "عنوان اختبار" },
  });
  fireEvent.change(screen.getByLabelText("وصف المشكلة"), {
    target: { value: "وصف خاص" },
  });
}
it("never sends private information on mount or promises external response time", () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  show();
  expect(fetch).not.toHaveBeenCalled();
  expect(
    screen.getByRole("complementary", { name: "حدود خدمة الدعم" }),
  ).toHaveTextContent("لا يعني تسجيل التذكرة ضمان وقت استجابة");
  expect(screen.getByRole("button", { name: "حفظ التذكرة" })).toBeDisabled();
});
it("waits for a validated server reply before claiming creation, clears submitted draft", async () => {
  let finish!: (r: Response) => void;
  const fetch = vi.fn(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  vi.stubGlobal("fetch", fetch);
  show();
  fill();
  fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
  expect(screen.getByRole("status")).toHaveTextContent("جارٍ تنفيذ");
  expect(screen.queryByText("حُفظت التذكرة في سجل الدعم.")).not.toBeInTheDocument();
  expect(fetch.mock.calls).toHaveLength(1);
  finish(new Response(JSON.stringify(supportDetail())));
  expect(await screen.findByText("حُفظت التذكرة في سجل الدعم.")).toBeVisible();
  expect(screen.getByLabelText("وصف المشكلة")).toHaveValue("");
  expect(screen.getByRole("region", { name: "تفاصيل التذكرة" })).toHaveTextContent(
    "نص خاص للاختبار",
  );
});
it("renders empty pages and explicitly reads a selected private ticket as escaped text", async () => {
  const detail = supportDetail();
  detail.messages[0].body = '<img src=x onerror="alert(1)">';
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(supportPage())))
    .mockResolvedValueOnce(new Response(JSON.stringify(detail)))
    .mockResolvedValueOnce(
      new Response(JSON.stringify({ ...supportPage(), items: [] })),
    );
  vi.stubGlobal("fetch", fetch);
  const view = show();
  fireEvent.click(screen.getByRole("button", { name: "تحميل التذاكر" }));
  fireEvent.click(await screen.findByRole("button", { name: supportTicket.subject }));
  expect(await screen.findByText(detail.messages[0].body)).toBeVisible();
  expect(view.container.querySelector("img")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "تحميل التذاكر" }));
  expect(await screen.findByText("لا توجد تذاكر متاحة في هذه الصفحة.")).toBeVisible();
});
it.each([401, 403, 404, 409, 413, 422, 500, 503])(
  "clears private results on%s and hides raw errors",
  async (status) => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(new Response(JSON.stringify(supportDetail())))
        .mockResolvedValueOnce(new Response("PRIVATE_TICKET_SECRET", { status })),
    );
    show();
    fill();
    fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
    await screen.findByRole("region", { name: "تفاصيل التذكرة" });
    fireEvent.click(screen.getByRole("button", { name: "تحديث التذكرة" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(
      screen.queryByRole("region", { name: "تفاصيل التذكرة" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("PRIVATE_TICKET_SECRET")).not.toBeInTheDocument();
  },
);
it("does not show a reply form for a closed ticket", async () => {
  const detail = supportDetail();
  detail.ticket.status = "closed";
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(detail))),
  );
  show();
  fill();
  fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
  await screen.findByRole("region", { name: "تفاصيل التذكرة" });
  expect(screen.queryByLabelText("رسالة متابعة")).not.toBeInTheDocument();
});
it("keeps a failed draft for retry but clears it on lost authentication", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response("unavailable", { status: 503 }))
    .mockResolvedValueOnce(new Response("denied", { status: 401 }));
  vi.stubGlobal("fetch", fetch);
  show();
  fill();
  fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
  await screen.findByRole("alert");
  expect(screen.getByLabelText("وصف المشكلة")).toHaveValue("وصف خاص");
  fireEvent.click(screen.getByRole("button", { name: "حفظ التذكرة" }));
  await waitFor(() => expect(screen.getByLabelText("وصف المشكلة")).toHaveValue(""));
});
