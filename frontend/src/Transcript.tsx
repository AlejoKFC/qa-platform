import { CSSProperties, ReactNode, useEffect, useRef } from "react";

export type Mark = { quote: string; tone: "fail" | "ok"; criterionId: string; criterionName: string };

type Props = {
  content: string;
  marks: Mark[];
  showMarks: boolean;
  focusId: string | null;
  onMarkClick: (criterionId: string) => void;
};

/** Resalta dentro de cada línea los fragmentos que la IA citó (solo si coinciden textualmente). */
function highlight(text: string, marks: Mark[], focusId: string | null, onClick: (id: string) => void): ReactNode[] {
  const lower = text.toLowerCase();
  const found = marks
    .map((mark) => ({ mark, start: lower.indexOf(mark.quote.toLowerCase()) }))
    .filter((m) => m.start >= 0 && m.mark.quote.length > 0)
    .sort((a, b) => a.start - b.start);
  const nodes: ReactNode[] = [];
  let cursor = 0;
  for (const { mark, start } of found) {
    if (start < cursor) continue; // se solapa con otro resaltado
    const end = start + mark.quote.length;
    if (start > cursor) nodes.push(text.slice(cursor, start));
    nodes.push(
      <mark
        key={`${mark.criterionId}-${start}`}
        className={`mark ${mark.tone}${focusId === mark.criterionId ? " focus" : ""}`}
        title={`${mark.criterionName} — click to see the analysis`}
        onClick={() => onClick(mark.criterionId)}
      >
        {text.slice(start, end)}
      </mark>,
    );
    cursor = end;
  }
  if (cursor < text.length) nodes.push(text.slice(cursor));
  return nodes;
}

export default function Transcript({ content, marks, showMarks, focusId, onMarkClick }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    ref.current?.querySelector(".mark.focus")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusId]);

  return (
    <div className="transcript" ref={ref}>
      {content.split("\n").map((line, index) => {
        const [speaker, ...rest] = line.split(": ");
        const hasSpeaker = rest.length > 0 && speaker.length < 20;
        const body = hasSpeaker ? rest.join(": ") : line;
        return (
          <p key={index} className={speaker === "Agent" ? "agent-line" : ""} style={{ "--i": index } as CSSProperties}>
            {hasSpeaker ? <strong>{speaker}: </strong> : null}
            {showMarks ? highlight(body, marks, focusId, onMarkClick) : body}
          </p>
        );
      })}
    </div>
  );
}
