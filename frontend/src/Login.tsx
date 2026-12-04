import { FormEvent, useState } from "react";
import { login } from "./api";
import AuthShell from "./AuthShell";

export default function Login({ onSignedIn }: { onSignedIn: (token: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { access_token } = await login(username.trim(), password);
      onSignedIn(access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      kicker="Analyst sign in"
      title="Welcome back"
      lede="Sign in with your analyst account. You will only see the campaign assigned to you."
      points={[
        "The AI scores every chat and ticket against the client's rubric.",
        "Your review queue starts with the cases that need you most.",
        "Approve, correct or keep in review: you have the last word.",
      ]}
    >
      <form onSubmit={submit}>
        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label>
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      </form>
      <p className="login-foot"><a href="#/staff">Staff access →</a></p>
    </AuthShell>
  );
}
