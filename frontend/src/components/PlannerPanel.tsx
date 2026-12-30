import type { Profile } from "../api/types";
import type { Endpoints } from "./mapData";
import PlaceSearch from "./PlaceSearch";
import ProfileToggle from "./ProfileToggle";
import RouteSummary from "./RouteSummary";
import type { RouteState } from "./useRoute";

interface PlannerPanelProps {
  endpoints: Endpoints;
  onEndpointsChange: (endpoints: Endpoints) => void;
  profile: Profile;
  onProfileChange: (profile: Profile) => void;
  route: RouteState;
}

/** The trip form and its result. It holds no state: App owns the values and passes them down. */
export default function PlannerPanel({ endpoints, onEndpointsChange, profile, onProfileChange, route }: PlannerPanelProps) {
  return (
    <section className="planner" aria-label="Plan a route">
      <p>Search for places, or select the start and then the end on the map.</p>
      <PlaceSearch
        label="Start (A)"
        value={endpoints.start}
        onChange={(start) => onEndpointsChange({ ...endpoints, start })}
      />
      <PlaceSearch
        label="End (B)"
        value={endpoints.end}
        onChange={(end) => onEndpointsChange({ ...endpoints, end })}
      />
      <ProfileToggle profile={profile} onChange={onProfileChange} />
      <RouteSummary state={route} />
    </section>
  );
}
