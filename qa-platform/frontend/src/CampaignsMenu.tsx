import { CSSProperties, useEffect, useState } from "react";
import { CampaignItem, listCampaigns, Role } from "./staffApi";
import { StatusChip } from "./StaffCommon";

type Props = {
  token: string;
  role: Role;
  mode: "all" | "approvals";
  onOpen: (campaign: CampaignItem) => void;
  onNew: () => void;
  onError: (error: unknown) => void;
};

function Card({ campaign, index, onOpen }: { campaign: CampaignItem; index: number; onOpen: () => void }) {
  return (
    <li style={{ "--i": index } as CSSProperties}>
      <button type="button" className="camp-card" onClick={onOpen} style={{ "--camp": campaign.primary_color ?? "var(--brand)" } as CSSProperties}>
        <span className="camp-bar" aria-hidden="true" />
        <span className="camp-top">
          <strong>{campaign.name}</strong>
          <StatusChip status={campaign.status} />
        </span>
        <span className="meta">{campaign.department ?? "No department"}</span>
        <span className="camp-foot">
          {campaign.channels.map((c) => <span key={c} className="channel">{c === "chat" ? "Chat" : "Ticket"}</span>)}
          <span className="meta">{campaign.analysts_count} {campaign.analysts_count === 1 ? "analyst" : "analysts"}</span>
        </span>
      </button>
    </li>
  );
}

export default function CampaignsMenu({ token, role, mode, onOpen, onNew, onError }: Props) {
  const [campaigns, setCampaigns] = useState<CampaignItem[] | null>(null);

  useEffect(() => {
    listCampaigns(token).then(setCampaigns).catch(onError);
  }, [token, mode]);

  if (campaigns === null) {
    return <div className="page" aria-busy="true"><div className="skeleton-block tall" /></div>;
  }
  const pending = campaigns.filter((c) => c.status === "pending_approval");
  const active = campaigns.filter((c) => c.status === "active");
  const inProgress = campaigns.filter((c) => c.status === "draft" || c.status === "rejected");

  if (mode === "approvals") {
    return (
      <div className="page">
        <h2 className="page-title">Waiting for your approval</h2>
        {pending.length === 0 ? (
          <p className="status">No requests are waiting for approval right now.</p>
        ) : (
          <ul className="camp-grid">{pending.map((c, i) => <Card key={c.id} campaign={c} index={i} onOpen={() => onOpen(c)} />)}</ul>
        )}
      </div>
    );
  }

  return (
    <div className="page">
      <h2 className="page-title">Campaigns</h2>
      <p className="meta">Pick a campaign to see its setup, rubric and analysts.</p>

      <h3 className="section-title">Active ({active.length})</h3>
      <ul className="camp-grid">
        {active.map((c, i) => <Card key={c.id} campaign={c} index={i} onOpen={() => onOpen(c)} />)}
        {role === "developer" && (
          <li style={{ "--i": active.length } as CSSProperties}>
            <button type="button" className="camp-card new" onClick={onNew}>
              <span className="plus" aria-hidden="true">+</span>
              <strong>New campaign</strong>
              <span className="meta">Basics, rubric analysis and an approval request</span>
            </button>
          </li>
        )}
      </ul>

      {pending.length + inProgress.length > 0 && (
        <>
          <h3 className="section-title">In progress ({pending.length + inProgress.length})</h3>
          <ul className="camp-grid">
            {[...pending, ...inProgress].map((c, i) => <Card key={c.id} campaign={c} index={i} onOpen={() => onOpen(c)} />)}
          </ul>
        </>
      )}
    </div>
  );
}
