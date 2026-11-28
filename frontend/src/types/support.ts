import { parseHistoryPage, validAwareTimestamp, validHistoryId } from "./history";
import type { HistoryCursor } from "./history";

export interface SupportTicket {
  id: string;
  subject: string;
  status: "open" | "closed";
  created_at: string;
  updated_at: string;
  expires_at: string;
}
export interface SupportMessage {
  id: string;
  ticket_id: string;
  author: "customer" | "founder";
  body: string;
  created_at: string;
}
export interface SupportPage {
  contract_version: "1.0";
  items: SupportTicket[];
  next_cursor: HistoryCursor | null;
}
export interface SupportDetail {
  contract_version: "1.0";
  ticket: SupportTicket;
  messages: SupportMessage[];
  next_cursor: HistoryCursor | null;
}
function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
function text(value: unknown, maximum: number): value is string {
  return (
    typeof value === "string" && value.trim().length > 0 && [...value].length <= maximum
  );
}
export function parseSupportTicket(value: unknown): SupportTicket {
  if (
    !record(value) ||
    !text(value.subject, 160) ||
    (value.status !== "open" && value.status !== "closed") ||
    !validAwareTimestamp(value.updated_at)
  )
    throw new Error("Invalid support ticket");
  const header = parseHistoryPage({
    contract_version: "1.0",
    items: [value],
    next_cursor: null,
  }).items[0];
  if (
    Date.parse(value.updated_at) < Date.parse(header.created_at) ||
    Date.parse(value.updated_at) >= Date.parse(header.expires_at)
  )
    throw new Error("Invalid support chronology");
  return {
    ...header,
    subject: value.subject,
    status: value.status,
    updated_at: value.updated_at,
  };
}
export function parseSupportMessage(value: unknown): SupportMessage {
  if (
    !record(value) ||
    !validHistoryId(value.id) ||
    !validHistoryId(value.ticket_id) ||
    (value.author !== "customer" && value.author !== "founder") ||
    !text(value.body, 4000) ||
    !validAwareTimestamp(value.created_at)
  )
    throw new Error("Invalid support message");
  return {
    id: value.id,
    ticket_id: value.ticket_id,
    author: value.author,
    body: value.body,
    created_at: value.created_at,
  };
}
export function parseSupportPage(value: unknown): SupportPage {
  const metadata = parseHistoryPage(value);
  if (!record(value) || !Array.isArray(value.items))
    throw new Error("Invalid support page");
  return { ...metadata, items: value.items.map(parseSupportTicket) };
}
export function parseSupportDetail(value: unknown): SupportDetail {
  if (
    !record(value) ||
    value.contract_version !== "1.0" ||
    !Array.isArray(value.messages)
  )
    throw new Error("Invalid support detail");
  const ticket = parseSupportTicket(value.ticket);
  const messages = value.messages.map(parseSupportMessage);
  const metadata = parseHistoryPage({
    contract_version: "1.0",
    items: messages.map((message) => ({ ...message, expires_at: ticket.expires_at })),
    next_cursor: value.next_cursor,
  });
  if (
    messages.some(
      (message) =>
        message.ticket_id !== ticket.id ||
        Date.parse(message.created_at) < Date.parse(ticket.created_at) ||
        Date.parse(message.created_at) > Date.parse(ticket.updated_at),
    )
  )
    throw new Error("Invalid support relationship");
  return {
    contract_version: "1.0",
    ticket,
    messages,
    next_cursor: metadata.next_cursor,
  };
}
