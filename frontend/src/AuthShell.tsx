import { ReactNode } from "react";

type Props = {
  /** Which door this is: analysts and staff sign in on different pages. */
  kicker: string;
  title: string;
  lede: string;
  points: string[];
  children: ReactNode;
};

/** Sign-in pages: the product on the left, the form on the right. */
export default function AuthShell({ kicker, title, lede, points, children }: Props) {
  return (
    <div className="auth-shell">
      <aside className="auth-brand" aria-label="About Quality Platform">
        <div className="auth-mark">
          <img src="/favicon.svg" alt="" width={36} height={36} />
          <span>Quality Platform</span>
        </div>
        <div className="auth-pitch">
          <p className="auth-claim">Every conversation reviewed. Analysts decide.</p>
          <ul>
            {points.map((point) => <li key={point}>{point}</li>)}
          </ul>
        </div>
        <p className="auth-foot">Synthetic demo data only.</p>
      </aside>
      <main className="login">
        <p className="auth-kicker">{kicker}</p>
        <h1>{title}</h1>
        <p className="lede">{lede}</p>
        {children}
      </main>
    </div>
  );
}
