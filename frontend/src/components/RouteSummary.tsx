import type { RouteFeature } from "../api/types";
import type { RouteState } from "./useRoute";

const METERS_PER_MILE = 1609.344;

/** Short distances in meters, longer ones in kilometers, always with miles. */
function formatDistance(meters: number): string {
  const metric = meters < 1000 ? `${Math.round(meters)} m` : `${(meters / 1000).toFixed(1)} km`;
  return `${metric} (${(meters / METERS_PER_MILE).toFixed(2)} mi)`;
}

function formatMinutes(minutes: number): string {
  return minutes < 1 ? "Less than 1 min" : `About ${Math.round(minutes)} min`;
}

function RouteDetails({ route }: { route: RouteFeature }) {
  const { distance_m, est_minutes, profile, warnings } = route.properties;
  return (
    <>
      <h2>{profile === "wheelchair" ? "Wheelchair route" : "Walking route"}</h2>
      <dl className="route-facts">
        <div>
          <dt>Time</dt>
          <dd>{formatMinutes(est_minutes)}</dd>
        </div>
        <div>
          <dt>Distance</dt>
          <dd>{formatDistance(distance_m)}</dd>
        </div>
      </dl>
      {warnings.length > 0 && (
        <>
          <h3>Watch for</h3>
          <ul className="warnings">
            {warnings.map((warning) => <li key={warning}>{warning}</li>)}
          </ul>
        </>
      )}
      {warnings.length === 0 && (
        <p>
          {profile === "wheelchair"
            ? "The map data shows no problems on this route."
            : "Walking routes may use stairs. Choose Wheelchair to avoid known barriers."}
        </p>
      )}
    </>
  );
}

/**
 * Show the result of the current route request.
 * The aria-live wrapper always stays on the page: screen readers announce changes inside an
 * existing live region, but can miss a region that appears together with its text.
 */
export default function RouteSummary({ state }: { state: RouteState }) {
  return (
    <section className="route-summary" aria-label="Route result" aria-live="polite" aria-busy={state.status === "loading"}>
      {state.status === "idle" && <p>Choose a start and an end to see a route.</p>}
      {state.status === "loading" && <p>Finding a route…</p>}
      {state.status === "error" && <p className="error"><strong>No route shown.</strong> {state.message}</p>}
      {state.status === "success" && <RouteDetails route={state.route} />}
    </section>
  );
}
