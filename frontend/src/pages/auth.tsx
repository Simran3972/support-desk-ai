import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, token, User } from "../api";
import { useAuth } from "../App";
import { ErrorBox, fieldError } from "../ui";

interface Tok { access_token: string; user: User }

function AuthForm({ mode }: { mode: "login" | "register" }) {
  const { setUser } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", email: "", password: "" });
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const body = mode === "login" ? { email: f.email, password: f.password } : f;
      const t = await api<Tok>(`/auth/${mode}`, "POST", body);
      token.set(t.access_token); setUser(t.user);
      nav(t.user.role === "customer" ? "/" : "/staff");
    } catch (x) { setErr(x); } finally { setBusy(false); }
  }
  const msg = err instanceof Error ? err.message : null;
  return (
    <form className="card narrow" onSubmit={submit} noValidate>
      <h1>{mode === "login" ? "Sign in" : "Create your account"}</h1>
      {mode === "register" && (
        <label>Name<input value={f.name} onChange={set("name")} required autoComplete="name" />
          <small className="fe">{fieldError(err, "name")}</small></label>
      )}
      <label>Email<input type="email" value={f.email} onChange={set("email")} required autoComplete="email" />
        <small className="fe">{fieldError(err, "email")}</small></label>
      <label>Password<input type="password" value={f.password} onChange={set("password")} required minLength={8} autoComplete={mode === "login" ? "current-password" : "new-password"} />
        <small className="fe">{fieldError(err, "password")}</small></label>
      <ErrorBox error={msg} />
      <button disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}</button>
      <p className="muted">{mode === "login" ? <>New here? <Link to="/register">Create an account</Link></> : <>Have an account? <Link to="/login">Sign in</Link></>}</p>
      {mode === "login" && <p className="muted hint">Demo: alice@shopdemo.com / Password@123 · staff: support@shopdemo.com / Support@123</p>}
    </form>
  );
}
export const Login = () => <AuthForm mode="login" />;
export const Register = () => <AuthForm mode="register" />;
