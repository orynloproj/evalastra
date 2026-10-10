import { useState } from "react";
import { Navigate } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "../app/auth";
import { Brand } from "../components/Logo";
import { Button } from "../components/ui/button";
import { Input, Label } from "../components/ui/field";
import { ApiError } from "../services/api";

const demos = [
  ["Alice Chen", "alice@demo.evalastra"],
  ["Bob Patel", "bob@demo.evalastra"],
  ["Charlie Nguyen", "charlie@demo.evalastra"],
  ["Dana Brooks", "dana@demo.evalastra"],
];

export function LoginPage() {
  const { me, login } = useAuth();
  const [email, setEmail] = useState("alice@demo.evalastra");
  const [password, setPassword] = useState("DemoPass123!");
  const [busy, setBusy] = useState(false);
  if (me) return <Navigate to="/" replace />;

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <section className="hidden bg-gradient-to-br from-navy via-brand to-cyan p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <Brand tone="dark" markClassName="h-14 w-auto" nameClassName="text-2xl" />
        <div>
          <h1 className="max-w-md text-5xl font-semibold leading-tight">Evaluate every agent with the same contract.</h1>
          <p className="mt-4 max-w-md text-sm text-blue-100">
            Single-turn, multi-turn, and human-in-the-loop runs against real HTTP endpoints. Scores stay on the server.
          </p>
        </div>
        <p className="text-xs text-blue-100">Demo workspace · password DemoPass123!</p>
      </section>
      <section className="flex items-center justify-center bg-page p-6">
        <form
          className="w-full max-w-md rounded-3xl border border-line bg-white p-8 shadow-card"
          onSubmit={async (event) => {
            event.preventDefault();
            setBusy(true);
            try {
              await login(email, password);
              toast.success("Signed in");
            } catch (error) {
              toast.error(error instanceof ApiError ? error.message : "Sign-in failed");
            } finally {
              setBusy(false);
            }
          }}
        >
          <Brand className="mb-5 lg:hidden" markClassName="h-10 w-auto" nameClassName="text-lg" />
          <h2 className="text-2xl font-semibold">Sign in</h2>
          <p className="mt-1 text-sm text-muted">Use a demo account or your team credentials.</p>
          <div className="mt-6 space-y-4">
            <div>
              <Label>Email</Label>
              <Input aria-label="Email" type="email" value={email} onChange={(event) => setEmail(event.target.value)} required />
            </div>
            <div>
              <Label>Password</Label>
              <Input aria-label="Password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} required />
            </div>
            <Button className="w-full" disabled={busy} type="submit">
              {busy ? "Signing in" : "Sign in"}
            </Button>
          </div>
          <div className="mt-6 grid grid-cols-2 gap-2">
            {demos.map(([name, demoEmail]) => (
              <button
                key={demoEmail}
                type="button"
                className="rounded-xl border border-line px-3 py-2 text-left text-xs hover:bg-soft"
                onClick={() => {
                  setEmail(demoEmail);
                  setPassword("DemoPass123!");
                }}
              >
                <span className="block font-medium text-ink">{name}</span>
                <span className="text-muted">Fill demo login</span>
              </button>
            ))}
          </div>
        </form>
      </section>
    </div>
  );
}
