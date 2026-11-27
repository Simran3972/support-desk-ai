import { FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, Escalation, Message, Ticket, TicketDetail } from "../api";
import { Badge, Empty, ErrorBox, money, Spinner, useLoad, when } from "../ui";
import { Thread } from "./customer";

export function StaffTickets() {
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [category, setCategory] = useState("");
  const qs = new URLSearchParams({ ...(q && { q }), ...(status && { status }), ...(priority && { priority }), ...(category && { category }) }).toString();
  const { data, error, loading } = useLoad(() => api<Ticket[]>(`/tickets?${qs}`), [qs]);
  return (
    <>
      <h1>Support tickets</h1>
      <div className="filters">
        <input placeholder="Search subject or description" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search tickets" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option>
          {["open", "in_progress", "waiting_customer", "escalated", "resolved", "closed"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={priority} onChange={(e) => setPriority(e.target.value)} aria-label="Priority">
          <option value="">All priorities</option>
          {["high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
          <option value="">All categories</option>
          {["refund", "delivery", "product", "payment", "other"].map((c) => <option key={c}>{c}</option>)}
        </select>
      </div>
      {loading ? <Spinner /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty text="No tickets match these filters." /> : (
        <div className="scroll"><table>
          <thead><tr><th>#</th><th>Subject</th><th>Customer</th><th>Priority</th><th>Status</th><th>Opened</th></tr></thead>
          <tbody>{data.map((t) => (
            <tr key={t.id}><td>{t.id}</td><td><Link to={`/staff/tickets/${t.id}`}>{t.subject}</Link></td><td>{t.customer_name}</td>
              <td><Badge value={t.priority} /></td><td><Badge value={t.status} /></td><td>{when(t.created_at)}</td></tr>))}</tbody>
        </table></div>)}
    </>
  );
}

function DecisionForm({ esc, onDone }: { esc: Escalation; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function decide(decision: string) {
    setBusy(true); setErr(null);
    try { await api(`/escalations/${esc.id}/decision`, "POST", { decision, note: note || null }); onDone(); }
    catch (x) { setErr((x as Error).message); }
    setBusy(false);
  }
  return (
    <div className="decide">
      <input placeholder="Note for the customer / record" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Decision note" />
      <small className="muted">A reason is required before rejecting.</small>
      <div className="btns">
        <button disabled={busy} onClick={() => decide("approve")}>Approve</button>
        <button disabled={busy || !note.trim()} className="danger" onClick={() => decide("reject")}>Reject</button>
        <button disabled={busy} className="ghost" onClick={() => decide("more_info")}>Request more info</button>
      </div>
      <ErrorBox error={err} />
    </div>
  );
}

function EscCard({ e, reload }: { e: Escalation; reload: () => void }) {
  return (
    <section className="card">
      <div className="row"><h3><Link to={`/staff/tickets/${e.ticket_id}`}>{e.ticket_subject}</Link></h3><Badge value={e.decision} /></div>
      <p className="muted">{e.customer_name}{e.order_id ? ` · order #${e.order_id}` : ""}{e.refund_amount ? ` · ${money(e.refund_amount)}` : ""} · priority {e.priority}</p>
      <p>{e.summary}</p>
      {e.internal_note && <p className="note">Last note: {e.internal_note}</p>}
      {["pending", "more_info"].includes(e.decision) && <DecisionForm esc={e} onDone={reload} />}
    </section>
  );
}

export function Escalations() {
  const [filter, setFilter] = useState("pending");
  const { data, error, loading, reload } = useLoad(() => api<Escalation[]>(`/escalations${filter ? `?decision=${filter}` : ""}`), [filter]);
  return (
    <>
      <div className="row"><h1>Escalation review</h1>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Decision filter">
          <option value="pending">Pending</option><option value="more_info">Waiting for info</option>
          <option value="approved">Approved</option><option value="rejected">Rejected</option><option value="">All</option>
        </select></div>
      {loading ? <Spinner /> : error ? <ErrorBox error={error} /> : !data?.length ? <Empty text="Nothing to review here. You're all caught up." /> :
        data.map((e) => <EscCard key={e.id} e={e} reload={reload} />)}
    </>
  );
}

export function StaffTicketPage() {
  const { id } = useParams();
  const { data: t, error, loading, reload } = useLoad(() => api<TicketDetail>(`/tickets/${id}`), [id]);
  const [reply, setReply] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  async function call(fn: () => Promise<unknown>) { setErr(null); try { await fn(); reload(); } catch (x) { setErr((x as Error).message); } }
  const send = (e: FormEvent) => { e.preventDefault(); call(async () => { await api<Message[]>(`/tickets/${id}/messages`, "POST", { content: reply }); setReply(""); }); };
  const addNote = (e: FormEvent) => { e.preventDefault(); call(async () => { await api(`/tickets/${id}/notes`, "POST", { content: note }); setNote(""); }); };
  const patch = (b: object) => call(() => api(`/tickets/${id}`, "PATCH", b));
  if (loading && !t) return <Spinner />;
  if (error || !t) return <ErrorBox error={error ?? "Ticket not found."} />;
  return (
    <>
      <div className="row"><h1>#{t.id} {t.subject}</h1><Badge value={t.status} /></div>
      <p className="muted">{t.customer_name} · {t.category} · {t.order_id ? `order #${t.order_id}` : "no order"} · opened {when(t.created_at)}</p>
      <div className="filters">
        <select value={t.status} onChange={(e) => patch({ status: e.target.value })} aria-label="Ticket status">
          {["open", "in_progress", "waiting_customer", "escalated", "resolved", "closed"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={t.priority} onChange={(e) => patch({ priority: e.target.value })} aria-label="Ticket priority">
          {["high", "medium", "low"].map((s) => <option key={s}>{s}</option>)}
        </select>
      </div>
      <ErrorBox error={err} />
      {t.escalations.map((e) => <EscCard key={e.id} e={e} reload={reload} />)}
      <section className="card chat">
        <h2>Conversation</h2>
        <Thread messages={t.messages} mine="staff" />
        <form className="send" onSubmit={send}>
          <input value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Reply to the customer" aria-label="Reply" maxLength={2000} />
          <button disabled={!reply.trim()}>Send reply</button>
        </form>
        <form className="send" onSubmit={addNote}>
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add an internal note (customer can't see this)" aria-label="Internal note" maxLength={2000} />
          <button className="ghost" disabled={!note.trim()}>Add note</button>
        </form>
      </section>
    </>
  );
}
