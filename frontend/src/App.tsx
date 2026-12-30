import { lazy, Suspense, useCallback, useState } from "react";
import type { Profile } from "./api/types";
import AskBox from "./components/AskBox";
import { addClickedPoint, type Bbox, endpointFromClick, type Endpoints } from "./components/mapData";
import NetworkLegend from "./components/NetworkLegend";
import PlannerPanel from "./components/PlannerPanel";
import { useNetwork } from "./components/useNetwork";
import { useRoute } from "./components/useRoute";

// ArcGIS is by far the largest dependency. Loading it separately lets the form appear first.
const MapView = lazy(() => import("./components/MapView"));

/**
 * The whole page. App owns the state that the panel and the map share, passes it down as props, and
 * gets changes back through callbacks, so the two always show the same trip.
 */
export default function App() {
  const [endpoints, setEndpoints] = useState<Endpoints>({ start: null, end: null });
  const [profile, setProfile] = useState<Profile>("standard");
  const [networkShown, setNetworkShown] = useState(false);
  const [viewBox, setViewBox] = useState<Bbox | null>(null);

  const route = useRoute(endpoints, profile);
  const { network, loading, error } = useNetwork(networkShown, viewBox, profile);

  const handleMapClick = useCallback((lat: number, lon: number) => {
    setEndpoints((current) => addClickedPoint(current, endpointFromClick(lat, lon)));
  }, []);

  // React applies both changes together, so this causes one route request, not two.
  function handleAskedTrip(nextEndpoints: Endpoints, nextProfile: Profile) {
    setEndpoints(nextEndpoints);
    setProfile(nextProfile);
  }

  // The map can settle again without having moved, for example after re-centering on the same route.
  // Keeping the same array tells React nothing changed, which avoids reloading the same network.
  const handleViewChange = useCallback((next: Bbox) => {
    setViewBox((current) => (current?.join() === next.join() ? current : next));
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <h1>Accessible Sidewalk Map</h1>
        <p>UW–Madison and downtown</p>
      </header>
      <main>
        <div className="side-panel">
          <AskBox endpoints={endpoints} profile={profile} onTrip={handleAskedTrip} />
          <PlannerPanel
            endpoints={endpoints}
            onEndpointsChange={setEndpoints}
            profile={profile}
            onProfileChange={setProfile}
            route={route}
          />
          <NetworkLegend shown={networkShown} onToggle={setNetworkShown} loading={loading} error={error} />
          <p className="data-note">Accessibility data can be incomplete. Check conditions along your route.</p>
        </div>
        <Suspense fallback={<p className="map-view map-message">Loading map…</p>}>
          <MapView
            start={endpoints.start}
            end={endpoints.end}
            route={route.status === "success" ? route.route : null}
            network={network}
            onMapClick={handleMapClick}
            onViewChange={handleViewChange}
          />
        </Suspense>
      </main>
    </div>
  );
}
