import { CSSProperties, useEffect, useState } from "react";
import { ApiError, getMe, Me, refreshSession } from "./api";
import Login from "./Login";
import SessionBanner from "./SessionBanner";
import { clearAllDrafts } from "./session";
import Workspace from "./Workspace";

const TOKEN_KEY = "qa_token";
const DEFAULT_CAMPAIGN_COLOR = "#419ebd";

// Solo se aceptan colores #rrggbb: el valor viene de la BD y se usa dentro de CSS.
const safeCampaignColor = (color?: string) => (color && /^#[0-9a-fA-F]{6}$/.test(color) ? color : DEFAULT_CAMPAIGN_COLOR);

function readToken(): string | null {
  try {
    return sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export default function App() {
  const [token, setToken] = useState<string | null>(readToken);
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  const signOut = () => {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
    } catch {
      /* sin almacenamiento disponible: no pasa nada */
    }
    setToken(null);
    setMe(null);
  };

  const signIn = (newToken: string) => {
    try {
      sessionStorage.setItem(TOKEN_KEY, newToken);
    } catch {
      /* la sesión durará solo mientras la pestaña siga abierta en memoria */
    }
    setError(null);
    setToken(newToken);
  };

  useEffect(() => {
    if (!token) return;
    getMe(token)
      .then(setMe)
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 401) signOut();
        else setError(err instanceof Error ? err.message : "Unexpected error");
      });
  }, [token]);

  // La marca (theme.css) es la de Horatio; el color de la campaña solo marca su identidad
  // (fila seleccionada, etiquetas). Antes del login es neutro: no revela qué clientes existen.
  const campaignColor = safeCampaignColor(me?.campaign.branding.primary_color);
  const style = { "--campaign": campaignColor } as CSSProperties;

  return (
    <div className="app" style={style}>
      {!token ? (
        <Login onSignedIn={signIn} />
      ) : me ? (
        <>
          <SessionBanner token={token} renew={refreshSession} onRenewed={signIn} onExpired={signOut} keepsDrafts />
          <Workspace
            token={token}
            me={me}
            onSignOut={() => {
              clearAllDrafts();
              signOut();
            }}
          />
        </>
      ) : (
        <p className="status" role="status">
          {error ?? "Loading your campaign…"}
        </p>
      )}
    </div>
  );
}
