export interface User { id: number; name: string; email: string; role: "customer" | "staff" | "admin" }
export interface Order { id: number; status: string; delivery_date: string | null; total_amount: number; category: string; item_name: string; refunds?: Refund[] }
export interface Refund { id: number; order_id: number; ticket_id: number | null; amount: number; reason: string; status: string; payment_ref: string | null; created_at: string }
export interface Message { id: number; sender_type: string; content: string; created_at: string }
export interface Escalation { id: number; ticket_id: number; refund_id: number | null; summary: string; priority: string; decision: string; internal_note: string | null; ticket_subject?: string; customer_name?: string; order_id?: number | null; refund_amount?: number | null; created_at: string }
export interface Ticket { id: number; customer_name?: string; order_id: number | null; subject: string; description: string; category: string; status: string; priority: string; created_at: string }
export interface TicketDetail extends Ticket { messages: Message[]; refunds: Refund[]; escalations: Escalation[] }

export class ApiError extends Error {
  constructor(public status: number, message: string, public details: { field: string; message: string }[] = []) { super(message); }
}

const KEY = "sd_token";
export const token = { get: () => localStorage.getItem(KEY), set: (t: string) => localStorage.setItem(KEY, t), clear: () => localStorage.removeItem(KEY) };

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch("/api" + path, {
      method,
      headers: { "Content-Type": "application/json", ...(token.get() ? { Authorization: `Bearer ${token.get()}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.error?.message ?? "Something went wrong.", data?.error?.details ?? []);
  return data as T;
}
