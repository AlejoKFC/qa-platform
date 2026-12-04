import { CSSProperties, KeyboardEvent, useEffect, useId, useState } from "react";
import { AgentSummary, searchAgents } from "./api";
import { useDebounced } from "./hooks";

type Props = {
  token: string;
  onSelect: (agent: AgentSummary) => void;
  label?: string;
  /** Compact: the label is only read by screen readers and the field fits a toolbar. */
  compact?: boolean;
};

export default function AgentSearch({ token, onSelect, label = "Search agent by full name", compact = false }: Props) {
  const [text, setText] = useState("");
  const [results, setResults] = useState<AgentSummary[]>([]);
  const [active, setActive] = useState(0);
  const [open, setOpen] = useState(false);
  const query = useDebounced(text.trim(), 220);
  const listId = useId();

  useEffect(() => {
    if (query.length < 2) {
      setResults([]);
      return;
    }
    let stale = false;
    searchAgents(token, query)
      .then((found) => {
        if (!stale) {
          setResults(found);
          setActive(0);
        }
      })
      .catch(() => !stale && setResults([]));
    return () => {
      stale = true;
    };
  }, [query, token]);

  const choose = (agent: AgentSummary) => {
    setText("");
    setResults([]);
    setOpen(false);
    onSelect(agent);
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown") setActive((i) => Math.min(i + 1, results.length - 1));
    else if (e.key === "ArrowUp") setActive((i) => Math.max(i - 1, 0));
    else if (e.key === "Enter" && results[active]) choose(results[active]);
    else if (e.key === "Escape") setOpen(false);
    else return;
    e.preventDefault();
  };

  const showList = open && query.length >= 2;
  return (
    <div className={compact ? "agent-search compact" : "agent-search"}>
      <label>
        {compact ? <span className="sr-only">{label}</span> : label}
        <input
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={onKeyDown}
          placeholder={compact ? "Filter by agent…" : "e.g. Valentina Ríos"}
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          autoComplete="off"
        />
      </label>
      {showList && (
        <ul id={listId} role="listbox" className="suggestions">
          {results.length === 0 ? (
            <li className="none">No matches in this campaign</li>
          ) : (
            results.map((agent, index) => (
              <li
                key={agent.id}
                role="option"
                aria-selected={index === active}
                className={index === active ? "on" : ""}
                onMouseDown={() => choose(agent)}
                style={{ "--i": index } as CSSProperties}
              >
                <span>{agent.full_name}</span>
                <span className="meta">
                  {agent.qa_avg !== null ? `QA ${agent.qa_avg}%` : "Not evaluated"} · {agent.evaluated} analyses
                </span>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
