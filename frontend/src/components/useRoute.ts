/** Hook that keeps the displayed route in step with the chosen start, end and profile. */
import { useEffect, useState } from "react";
import { getRoute } from "../api/client";
import type { Profile, RouteFeature } from "../api/types";
import { errorMessage } from "./errorMessage";
import type { Endpoint, Endpoints } from "./mapData";

/** Exactly one of these is true at a time, so "loading and failed" cannot be represented. */
export type RouteState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; route: RouteFeature }
  | { status: "error"; message: string };

/** The API's from= and to= values are lat,lon (GeoJSON is the other way round). */
function toLatLon(point: Endpoint): string {
  return `${point.lat.toFixed(6)},${point.lon.toFixed(6)}`;
}

/** Request a route whenever both ends are known, and again when any input changes. */
export function useRoute({ start, end }: Endpoints, profile: Profile): RouteState {
  const [state, setState] = useState<RouteState>({ status: "idle" });

  useEffect(() => {
    if (!start || !end) {
      setState({ status: "idle" });
      return;
    }
    // React runs the cleanup below before the next request starts. A slow, outdated response then
    // sees current === false and cannot overwrite the newer route.
    let current = true;
    setState({ status: "loading" });
    getRoute({
      profile,
      ...(start.placeId === undefined ? { from: toLatLon(start) } : { fromPlace: start.placeId }),
      ...(end.placeId === undefined ? { to: toLatLon(end) } : { toPlace: end.placeId }),
    })
      .then((route) => {
        if (current) setState({ status: "success", route });
      })
      .catch((error: unknown) => {
        if (current) setState({ status: "error", message: errorMessage(error) });
      });
    return () => {
      current = false;
    };
  }, [start, end, profile]);

  return state;
}
