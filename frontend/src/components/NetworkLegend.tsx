import { STATUS_ORDER, STATUS_STYLES } from "./mapData";

interface NetworkLegendProps {
  shown: boolean;
  onToggle: (shown: boolean) => void;
  loading: boolean;
  error: string | null;
}

/** SVG dash lengths that resemble the ArcGIS line patterns of the same name. */
const DASHES = { solid: undefined, dash: "9 5", "short-dot": "3 3" };

/** Turn the network layer on or off, and explain its colors and line patterns in words. */
export default function NetworkLegend({ shown, onToggle, loading, error }: NetworkLegendProps) {
  return (
    <section className="network-legend" aria-label="Sidewalk network">
      <label className="network-switch">
        <input type="checkbox" checked={shown} onChange={(event) => onToggle(event.target.checked)} />
        Show network
      </label>
      {shown && (
        <>
          <ul>
            {STATUS_ORDER.map((status) => {
              const { label, description, color, pattern } = STATUS_STYLES[status];
              return (
                <li key={status}>
                  <svg width="36" height="8" aria-hidden="true">
                    <line x1="0" y1="4" x2="36" y2="4" stroke={color} strokeWidth="5" strokeDasharray={DASHES[pattern]} />
                  </svg>
                  <span><strong>{label}</strong>: {description}</span>
                </li>
              );
            })}
          </ul>
          <p>Select a line on the map for details.</p>
        </>
      )}
      <div aria-live="polite">
        {loading && <p>Loading network…</p>}
        {error && <p className="error"><strong>Network not loaded.</strong> {error}</p>}
      </div>
    </section>
  );
}
