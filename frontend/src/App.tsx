import { createContext, useContext, useEffect, useState } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, token, User } from "./api";
import { Spinner } from "./ui";
import { Login, Register } from "./pages/auth";
import { AssistantChat, Dashboard, NewTicket, OrderPage, TicketChat } from "./pages/customer";
import { Escalations, StaffTicketPage, StaffTickets } from "./pages/staff";

interface Auth { user: User | null; setUser: (u: User | null) => void }
const Ctx = createContext<Auth>({ user: null, setUser: () => {} });
export const useAuth = () => useContext(Ctx);
const isStaff = (u: User) => u.role !== "customer";

function Guard({ staff, children }: { staff?: boolean; children: JSX.Element }) {
  const { user } = useAuth();
  if (!user) return <Navigate to="/login" replace />;
  if (staff && !isStaff(user)) return <Navigate to="/" replace />;
  if (!staff && isStaff(user)) return <Navigate to="/staff" replace />;
  return children;
}

function AppShell({ user, onLogout, children }: { user: User; onLogout: () => void; children: JSX.Element }) {
  const staff = isStaff(user);
  const location = useLocation();
  const links = staff
    ? [{ to: "/staff", label: "Tickets", icon: "▤" }, { to: "/staff/escalations", label: "Escalations", icon: "⚑" }]
    : [
        { to: "/", label: "Overview", icon: "▦" },
        { to: "/assistant", label: "AI Assistant", icon: "✦" },
        { to: "/tickets/new", label: "Create ticket", icon: "+" },
      ];
  const active = (to: string) => to === "/" ? location.pathname === "/" : location.pathname === to || location.pathname.startsWith(to + "/");

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link to={staff ? "/staff" : "/"} className="brand">
          <span className="brand-mark">S</span>
          <span>support<span className="brand-light">desk</span><small>HELP CENTER</small></span>
        </Link>
        <div className="sidebar-label">WORKSPACE</div>
        <nav className="side-nav" aria-label="Main navigation">
          {links.map((item) => (
            <Link key={item.to} to={item.to} className={active(item.to) ? "side-link active" : "side-link"}>
              <span className="side-icon">{item.icon}</span>{item.label}
            </Link>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-help">
          <div className="help-orb">?</div>
          <strong>{staff ? "Need a hand?" : "We're here to help"}</strong>
          <p>{staff ? "Review escalations and keep customers informed." : "Create a ticket and our team will help you."}</p>
          {!staff && <Link to="/tickets/new">Contact support <span>→</span></Link>}
        </div>
        <div className="sidebar-user">
          <div className="avatar">{user.name.slice(0, 1).toUpperCase()}</div>
          <div className="user-meta"><strong>{user.name}</strong><span>{staff ? "Support team" : "Customer account"}</span></div>
          <button className="icon-button" onClick={onLogout} title="Sign out" aria-label="Sign out">↗</button>
        </div>
      </aside>
      <div className="workspace">
        <header className="app-topbar">
          <div className="mobile-brand"><span className="brand-mark">S</span> supportdesk</div>
          <div className="topbar-context">{staff ? "SUPPORT WORKSPACE" : "CUSTOMER PORTAL"}</div>
          <div className="topbar-right">
            <span className="status-dot" /> All systems operational
            <div className="topbar-avatar">{user.name.slice(0, 1).toUpperCase()}</div>
          </div>
        </header>
        <main className="page-content">{children}</main>
        <footer className="app-footer">Support Desk <span>•</span> Built to make support simpler</footer>
      </div>
    </div>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(!token.get());
  const nav = useNavigate();

  useEffect(() => {
    if (token.get()) api<User>("/auth/me").then(setUser).catch(() => token.clear()).finally(() => setReady(true));
  }, []);

  const logout = () => { token.clear(); setUser(null); nav("/login"); };
  if (!ready) return <Spinner />;

  return (
    <Ctx.Provider value={{ user, setUser }}>
      {user ? (
        <AppShell user={user} onLogout={logout}>
          <Routes>
            <Route path="/" element={<Guard><Dashboard /></Guard>} />
            <Route path="/assistant" element={<Guard><AssistantChat key={user.id} customerId={user.id} /></Guard>} />
            <Route path="/tickets/new" element={<Guard><NewTicket /></Guard>} />
            <Route path="/tickets/:id" element={<Guard><TicketChat /></Guard>} />
            <Route path="/orders/:id" element={<Guard><OrderPage /></Guard>} />
            <Route path="/staff" element={<Guard staff><StaffTickets /></Guard>} />
            <Route path="/staff/tickets/:id" element={<Guard staff><StaffTicketPage /></Guard>} />
            <Route path="/staff/escalations" element={<Guard staff><Escalations /></Guard>} />
            <Route path="*" element={<Navigate to={isStaff(user) ? "/staff" : "/"} replace />} />
          </Routes>
        </AppShell>
      ) : (
        <div className="auth-layout">
          <div className="auth-brand-panel">
            <div className="auth-brand"><span className="brand-mark">S</span> supportdesk</div>
            <div className="auth-message">
              <span className="eyebrow">SUPPORT, SIMPLIFIED</span>
              <h1>Good support<br />starts with<br /><em>being heard.</em></h1>
              <p>One place to manage your orders, get answers, and stay up to date on every request.</p>
            </div>
            <div className="auth-panel-foot">A better support experience, from first message to resolution.</div>
          </div>
          <div className="auth-form-panel">
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/register" element={<Register />} />
              <Route path="*" element={<Navigate to="/login" replace />} />
            </Routes>
          </div>
        </div>
      )}
    </Ctx.Provider>
  );
}
