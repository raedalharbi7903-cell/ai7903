import { requestJson } from "./http";
import {
  parseSupportDetail,
  parseSupportMessage,
  parseSupportPage,
  parseSupportTicket,
} from "../types/support";
import type { SupportTicket } from "../types/support";
import { validHistoryId } from "../types/history";
import type { HistoryCursor } from "../types/history";
export const supportMessages = {
  unavailable: "تعذّر تنفيذ طلب الدعم. حاول مجدداً.",
  invalidResponse: "تعذّر التحقق من استجابة الدعم.",
  statuses: {
    401: "يلزم تسجيل دخول موثوق لعرض الدعم.",
    403: "لا تملك صلاحية تنفيذ هذا الطلب.",
    404: "التذكرة غير متاحة.",
    409: "التذكرة مغلقة أو تغيّرت حالتها؛ حدّثها قبل المحاولة.",
    413: "الرسالة أكبر من الحد المسموح.",
    422: "تحقق من عنوان التذكرة ونص الرسالة.",
    503: "خدمة الدعم غير مفعّلة حالياً.",
  },
};
const root = (founder: boolean) =>
  founder ? "/founder/support/tickets" : "/support/tickets";
function path(id: string, founder: boolean) {
  if (!validHistoryId(id)) throw new Error("Invalid support identifier");
  return `${root(founder)}/${encodeURIComponent(id)}`;
}
function query(cursor?: HistoryCursor) {
  const value = new URLSearchParams({ limit: "20" });
  if (cursor) {
    value.set("before_created_at", cursor.created_at);
    value.set("before_id", cursor.id);
  }
  return value;
}
export function requestSupportPage(
  cursor?: HistoryCursor,
  signal?: AbortSignal,
  founder = false,
) {
  return requestJson(
    `${root(founder)}?${query(cursor)}`,
    { method: "GET", signal },
    parseSupportPage,
    supportMessages,
  );
}
export function requestSupportDetail(
  id: string,
  cursor?: HistoryCursor,
  signal?: AbortSignal,
  founder = false,
) {
  return requestJson(
    `${path(id, founder)}?${query(cursor)}`,
    { method: "GET", signal },
    (value) => {
      const detail = parseSupportDetail(value);
      if (detail.ticket.id !== id) throw new Error("Mismatched ticket");
      return detail;
    },
    supportMessages,
  );
}
export function createSupportTicket(
  subject: string,
  body: string,
  signal?: AbortSignal,
) {
  return requestJson(
    "/support/tickets",
    {
      method: "POST",
      body: JSON.stringify({ subject, body }),
      headers: { "Content-Type": "application/json" },
      signal,
    },
    parseSupportDetail,
    supportMessages,
  );
}
export function replyToSupportTicket(
  id: string,
  body: string,
  signal?: AbortSignal,
  founder = false,
) {
  return requestJson(
    `${path(id, founder)}/messages`,
    {
      method: "POST",
      body: JSON.stringify({ body }),
      headers: { "Content-Type": "application/json" },
      signal,
    },
    (value) => {
      const message = parseSupportMessage(value);
      if (
        message.ticket_id !== id ||
        message.author !== (founder ? "founder" : "customer")
      )
        throw new Error("Mismatched reply");
      return message;
    },
    supportMessages,
  );
}

export function updateFounderTicketStatus(
  id: string,
  status: SupportTicket["status"],
  signal: AbortSignal,
) {
  return requestJson(
    `${path(id, true)}/status`,
    {
      method: "POST",
      body: JSON.stringify({ status }),
      headers: { "Content-Type": "application/json" },
      signal,
    },
    (value) => {
      const ticket = parseSupportTicket(value);
      if (ticket.id !== id || ticket.status !== status)
        throw new Error("Mismatched status");
      return ticket;
    },
    supportMessages,
  );
}
