import type { SupportDetail, SupportMessage, SupportTicket } from "../types/support";
export const supportTicket: SupportTicket = {
  id: "00000000-0000-4000-8000-000000000001",
  subject: "مشكلة اختبار",
  status: "open",
  created_at: "2026-11-05T10:00:00Z",
  updated_at: "2026-11-05T10:00:00Z",
  expires_at: "2026-11-06T10:00:00Z",
};
export const supportMessage: SupportMessage = {
  id: "00000000-0000-4000-8000-000000000002",
  ticket_id: supportTicket.id,
  author: "customer",
  body: "نص خاص للاختبار",
  created_at: supportTicket.created_at,
};
export function supportDetail(): SupportDetail {
  return {
    contract_version: "1.0",
    ticket: { ...supportTicket },
    messages: [{ ...supportMessage }],
    next_cursor: null,
  };
}
export function supportPage() {
  return { contract_version: "1.0", items: [{ ...supportTicket }], next_cursor: null };
}
