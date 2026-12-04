import { FormEvent, useState } from "react";
import AuthShell from "./AuthShell";
import { staffLogin } from "./staffApi";

export default function StaffLogin({ onSignedIn }: { onSignedIn: (token: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSignedIn((await staffLogin(username.trim(), password)).access_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unexpected error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      kicker="Staff access"
      title="Campaign setup"
      lede="Developers set up campaigns and analyst accounts. Managers sign in here to approve requests."
      points={[
        "Upload the client's rubric and check how the AI reads it.",
        "Import interactions, with customer data removed before saving.",
        "Staff accounts never see customer conversations.",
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
      <p className="login-foot"><a href="#/">← Analyst sign in</a></p>
    </AuthShell>
  );
}
