import { expect, it } from "vitest";
import {
  parseSupportDetail,
  parseSupportMessage,
  parseSupportPage,
  parseSupportTicket,
} from "./support";
import {
  supportDetail,
  supportMessage,
  supportPage,
  supportTicket,
} from "../test/support";
it("keeps only public fields and preserves text without interpreting HTML", () => {
  expect(parseSupportTicket({ ...supportTicket, owner_key: "private" })).toEqual(
    supportTicket,
  );
  expect(
    parseSupportMessage({ ...supportMessage, body: "<script>private</script>" }).body,
  ).toBe("<script>private</script>");
  expect(parseSupportDetail(supportDetail())).toEqual(supportDetail());
});
it.each([
  { subject: " " },
  { subject: "x".repeat(161) },
  { status: "resolved" },
  { id: "../private" },
  { updated_at: "2026-02-30T00:00:00Z" },
  { updated_at: "2026-11-04T10:00:00Z" },
  { updated_at: supportTicket.expires_at },
  { expires_at: supportTicket.created_at },
])("rejects malformed ticket%j", (patch) =>
  expect(() => parseSupportTicket({ ...supportTicket, ...patch })).toThrow(),
);
it.each([
  { body: "" },
  { body: "x".repeat(4001) },
  { author: "admin" },
  { ticket_id: "invalid" },
  { created_at: "2026-11-05" },
])("rejects malformed message%j", (patch) =>
  expect(() => parseSupportMessage({ ...supportMessage, ...patch })).toThrow(),
);
it("validates relationship, message time, cursor, uniqueness and response version", () => {
  const value = supportDetail();
  for (const changed of [
    { ...value, messages: [{ ...supportMessage, ticket_id: supportMessage.id }] },
    { ...value, messages: [{ ...supportMessage, created_at: "2026-11-04T10:00:00Z" }] },
    { ...value, messages: [supportMessage, supportMessage] },
    {
      ...value,
      next_cursor: { id: supportTicket.id, created_at: supportMessage.created_at },
    },
    { ...value, contract_version: "2.0" },
  ])
    expect(() => parseSupportDetail(changed)).toThrow();
  expect(() =>
    parseSupportPage({ ...supportPage(), items: [supportTicket, supportTicket] }),
  ).toThrow();
  expect(
    parseSupportDetail({
      ...value,
      next_cursor: { id: supportMessage.id, created_at: supportMessage.created_at },
    }).next_cursor?.id,
  ).toBe(supportMessage.id);
});
