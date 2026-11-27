import { FormEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, Message, Order, Refund, Ticket, TicketDetail } from "../api";
import { shouldShowProviderUnavailableWarning } from "../assistantProviderWarning.mjs";
import { Badge, Empty, ErrorBox, fieldError, money, Spinner, useLoad, when } from "../ui";

export function Dashboard() {
  const orders = useLoad(() => api<Order[]>("/orders"));
  const tickets = useLoad(() => api<Ticket[]>("/tickets"));
  const refunds = useLoad(() => api<Refund[]>("/refunds"));
  const open = tickets.data?.filter((t) => !["resolved", "closed"].includes(t.status)) ?? [];
  return (
    <>
      <div className="row"><h1>Your dashboard</h1><Link className="btn" to="/tickets/new">New ticket</Link></div>
      <div className="grid">
        <section className="card">
          <h2>Recent orders</h2>
          {orders.loading ? <Spinner /> : orders.error ? <ErrorBox error={orders.error} /> : !orders.data?.length ? <Empty text="No orders yet." /> :
            <ul className="list">{orders.data.slice(0, 6).map((o) => (
              <li key={o.id}><Link to={`/orders/${o.id}`}>#{o.id} {o.item_name}</Link><span>{money(o.total_amount)} <Badge value={o.status} /></span></li>))}</ul>}
        </section>
        <section className="card">
          <h2>Open tickets ({open.length})</h2>
          {tickets.loading ? <Spinner /> : tickets.error ? <ErrorBox error={tickets.error} /> : !tickets.data?.length ? <Empty text="No tickets. Create one if you need help." /> :
            <ul className="list">{open.slice(0, 8).map((t) => (
              <li key={t.id}><Link to={`/tickets/${t.id}`}>{t.subject}</Link><Badge value={t.status} /></li>))}</ul>}
        </section>
        <section className="card">
          <h2>Refunds</h2>
          {refunds.loading ? <Spinner /> : refunds.error ? <ErrorBox error={refunds.error} /> : !refunds.data?.length ? <Empty text="No refund requests." /> :
            <ul className="list">{refunds.data.map((r) => (
              <li key={r.id}><Link to={`/orders/${r.order_id}`}>Order #{r.order_id}</Link><span>{money(r.amount)} <Badge value={r.status} /></span></li>))}</ul>}
        </section>
      </div>
    </>
  );
}

export function NewTicket() {
  const nav = useNavigate();
  const orders = useLoad(() => api<Order[]>("/orders"));
  const [f, setF] = useState({ category: "refund", subject: "", description: "", order_id: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr(null);
    try {
      const t = await api<Ticket>("/tickets", "POST", { ...f, order_id: f.order_id ? Number(f.order_id) : null });
      nav(`/tickets/${t.id}`);
    } catch (x) { setErr(x); setBusy(false); }
  }
  const up = (k: string) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <form className="card narrow" onSubmit={submit} noValidate>
      <h1>Create a support ticket</h1>
      <label>Category
        <select value={f.category} onChange={up("category")}>
          {["refund", "delivery", "product", "payment", "other"].map((c) => <option key={c}>{c}</option>)}
        </select></label>
      <label>Related order (optional)
        {orders.loading && <small className="muted" role="status">Loading orders…</small>}
        {orders.error && <small className="fe" role="alert">{orders.error}</small>}
        {!orders.loading && !orders.error && !orders.data?.length && <small className="muted">No orders available.</small>}
        <select value={f.order_id} onChange={up("order_id")} disabled={orders.loading || !!orders.error}>
          <option value="">No specific order</option>
          {orders.data?.map((o) => <option key={o.id} value={o.id}>#{o.id} {o.item_name}</option>)}
        </select></label>
      <label>Subject<input value={f.subject} onChange={up("subject")} maxLength={150} />
        <small className="fe">{fieldError(err, "subject")}</small></label>
      <label>Describe the problem<textarea rows={5} value={f.description} onChange={up("description")} maxLength={2000} />
        <small className="fe">{fieldError(err, "description")}</small></label>
      <ErrorBox error={err instanceof Error ? err.message : null} />
      <button disabled={busy}>{busy ? "Creating…" : "Create ticket"}</button>
    </form>
  );
}

export function Thread({ messages, mine }: { messages: Message[]; mine: string }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [messages.length]);
  if (!messages.length) return <Empty text="No messages yet." />;
  return (
    <div className="thread" aria-live="polite">
      {messages.map((m) => (
        <div key={m.id} className={`msg ${m.sender_type === mine ? "me" : "them"} s-${m.sender_type}`}>
          <small>{label(m.sender_type)} · {when(m.created_at)}</small>
          <p>{m.content}</p>
        </div>))}
      <div ref={end} />
    </div>
  );
}
const label = (s: string) => ({ customer: "Customer", agent: "AI assistant", staff: "Support staff", system: "System", internal_note: "Internal note" }[s] ?? s);

export function TicketChat() {
  const { id } = useParams();
  const { data: t, error, loading, reload } = useLoad(() => api<TicketDetail>(`/tickets/${id}`), [id]);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendErr, setSendErr] = useState<string | null>(null);
  async function send(e: FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    setSending(true); setSendErr(null);
    try { await api(`/tickets/${id}/messages`, "POST", { content: text }); setText(""); } catch (x) { setSendErr((x as Error).message); }
    setSending(false); reload();
  }
  if (loading && !t) return <Spinner />;
  if (error || !t) return <ErrorBox error={error ?? "Ticket not found."} />;
  return (
    <>
      <div className="row"><h1>{t.subject}</h1><Badge value={t.status} /></div>
      <p className="muted">{t.category} · {t.order_id ? <Link to={`/orders/${t.order_id}`}>Order #{t.order_id}</Link> : "no order linked"} · opened {when(t.created_at)}</p>
      {t.refunds.map((r) => <p key={r.id} className="note">Refund of {money(r.amount)} for order #{r.order_id}: <Badge value={r.status} /></p>)}
      <section className="card chat">
        <Thread messages={t.messages} mine="customer" />
        {t.status === "closed" ? <p className="muted">This ticket is closed.</p> : (
          <form className="send" onSubmit={send}>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about an order, refund or policy…" maxLength={2000} aria-label="Message" />
            <button disabled={sending || !text.trim()}>{sending ? "Sending…" : "Send"}</button>
          </form>)}
        <ErrorBox error={sendErr} />
      </section>
    </>
  );
}

export function AssistantChat({ customerId }: { customerId: number }) {
  const storageKey = `sd_assistant_ticket_${customerId}`;
  const [ticketId, setTicketId] = useState<number | null>(null);
  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [sendErr, setSendErr] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const savedId = sessionStorage.getItem(storageKey);
    if (!savedId || !/^[1-9]\d*$/.test(savedId)) {
      if (savedId) sessionStorage.removeItem(storageKey);
      setLoading(false);
      return () => { active = false; };
    }

    const id = Number(savedId);
    setLoading(true);
    api<TicketDetail>(`/tickets/${id}`)
      .then((data) => {
        if (active) { setTicketId(id); setTicket(data); setLoadErr(null); }
      })
      .catch((error: Error) => {
        if (active) setLoadErr(error.message);
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [storageKey]);

  function startNewConversation() {
    sessionStorage.removeItem(storageKey);
    setTicketId(null);
    setTicket(null);
    setLoadErr(null);
    setSendErr(null);
    setText("");
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    const question = text.trim();
    if (!question || sending) return;

    setSending(true);
    setSendErr(null);
    let activeTicketId = ticketId;
    try {
      if (!activeTicketId) {
        const created = await api<Ticket>("/tickets", "POST", {
          category: "other",
          subject: "AI Assistant conversation",
          description: "Conversation started from the AI Assistant.",
        });
        activeTicketId = created.id;
        sessionStorage.setItem(storageKey, String(created.id));
        setTicketId(created.id);
      }

      await api<Message[]>(`/tickets/${activeTicketId}/messages`, "POST", { content: question });
      setText("");
      setTicket(await api<TicketDetail>(`/tickets/${activeTicketId}`));
    } catch (error) {
      setSendErr((error as Error).message);
      if (activeTicketId) {
        try {
          setTicket(await api<TicketDetail>(`/tickets/${activeTicketId}`));
        } catch (reloadError) {
          setSendErr(`${(error as Error).message} The conversation could not be refreshed: ${(reloadError as Error).message}`);
        }
      }
    } finally {
      setSending(false);
    }
  }

  if (loading) return <Spinner />;
  const providerUnavailable = shouldShowProviderUnavailableWarning(ticket?.messages ?? [], sending);

  return (
    <>
      <div className="row">
        <h1>AI Assistant</h1>
        {ticket && <button className="ghost" onClick={startNewConversation} disabled={sending}>New conversation</button>}
      </div>
      <p className="muted">
        Ask about your orders, returns, or refunds. This conversation is saved as a support ticket so the team can follow up.
      </p>
      {loadErr && (
        <section className="card">
          <ErrorBox error={`Could not load your saved AI conversation. ${loadErr}`} />
          <button className="ghost" onClick={startNewConversation}>Start a new conversation</button>
        </section>
      )}
      {!loadErr && !ticket && (
        <p className="note">Send a question to start a conversation. You can ask the assistant to connect you with support at any time.</p>
      )}
      {ticket && (
        <section className="card chat">
          <div className="row">
            <strong>Conversation #{ticket.id}</strong>
            <Link to={`/tickets/${ticket.id}`}>View support ticket</Link>
          </div>
          <Thread messages={ticket.messages} mine="customer" />
          {providerUnavailable && (
            <p className="note" role="status">The AI provider is unavailable. Your message was saved and sent to support.</p>
          )}
          {ticket.status === "closed" ? (
            <p className="muted">This conversation is closed. Start a new conversation to ask another question.</p>
          ) : (
            <form className="send" onSubmit={send}>
              <input
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="Ask a question…"
                maxLength={2000}
                aria-label="Message for AI Assistant"
                disabled={sending}
              />
              <button disabled={sending || !text.trim()}>{sending ? "Sending…" : "Send"}</button>
            </form>
          )}
          {sending && <p className="muted" role="status">Sending your question to the assistant…</p>}
          <ErrorBox error={sendErr} />
        </section>
      )}
      {!ticket && !loadErr && (
        <form className="card chat" onSubmit={send}>
          <label htmlFor="assistant-message">Your question</label>
          <textarea
            id="assistant-message"
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder="For example: What is the return window for headphones?"
            maxLength={2000}
            rows={3}
            disabled={sending}
          />
          <div className="send">
            <button disabled={sending || !text.trim()}>{sending ? "Starting conversation…" : "Ask AI Assistant"}</button>
          </div>
          {sending && <p className="muted" role="status">Creating your support conversation…</p>}
          <ErrorBox error={sendErr} />
        </form>
      )}
    </>
  );
}

const STEPS = ["Requested", "Under review", "Decision"];
function Progress({ r }: { r: Refund }) {
  const stage = r.status === "pending_review" ? 1 : 2;
  return (
    <div className="progress">
      {STEPS.map((s, i) => <span key={s} className={i <= stage ? "done" : ""}>{i === 2 && stage === 2 ? (r.status === "rejected" ? "Rejected" : "Refunded") : s}</span>)}
    </div>
  );
}

export function OrderPage() {
  const { id } = useParams();
  const { data: o, error, loading } = useLoad(() => api<Order>(`/orders/${id}`), [id]);
  if (loading) return <Spinner />;
  if (error || !o) return <ErrorBox error={error ?? "Order not found."} />;
  return (
    <>
      <div className="row"><h1>Order #{o.id}</h1><Badge value={o.status} /></div>
      <section className="card">
        <dl className="kv">
          <dt>Item</dt><dd>{o.item_name}</dd><dt>Category</dt><dd>{o.category}</dd>
          <dt>Total</dt><dd>{money(o.total_amount)}</dd>
          <dt>Delivered</dt><dd>{o.delivery_date ?? "Not delivered yet"}</dd>
        </dl>
      </section>
      <h2>Refund progress</h2>
      {!o.refunds?.length ? <Empty text="No refund requested for this order. Open a ticket to ask for one." /> :
        o.refunds.map((r) => (
          <section key={r.id} className="card">
            <p>{money(r.amount)} · <Badge value={r.status} />{r.payment_ref && <span className="muted"> ref {r.payment_ref}</span>}</p>
            <Progress r={r} />
          </section>))}
    </>
  );
}
