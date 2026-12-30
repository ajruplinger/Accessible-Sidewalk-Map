/**
 * Plain data types and pure functions behind the map.
 *
 * Nothing here imports React or ArcGIS, so every rule can be tested without a browser or a map.
 */
import type { NetworkCollection, NetworkStatus, Place } from "../api/types";

/** Longitude and latitude edges in the order the API expects: min lon, min lat, max lon, max lat. */
export type Bbox = [number, number, number, number];

/** The mapped area from PLAN.md §1. */
export const STUDY_AREA: Bbox = [-89.43, 43.06, -89.375, 43.085];

/** One end of a route: a named place (has a placeId) or a spot clicked on the map (does not). */
export interface Endpoint {
  label: string;
  lat: number;
  lon: number;
  placeId?: number;
}

/** The two ends of the trip. Either can be missing while the user is still choosing. */
export interface Endpoints {
  start: Endpoint | null;
  end: Endpoint | null;
}

/** Turn a search result into a route end. */
export function endpointFromPlace(place: Place): Endpoint {
  return { label: place.name, lat: place.lat, lon: place.lon, placeId: place.id };
}

/** Turn a map click into a route end, labelled with its coordinates. */
export function endpointFromClick(lat: number, lon: number): Endpoint {
  return { label: `Map point ${lat.toFixed(5)}, ${lon.toFixed(5)}`, lat, lon };
}

/**
 * Decide what a map click means: fill the start, then the end.
 * When both are already set, the click begins a new trip.
 */
export function addClickedPoint(current: Endpoints, clicked: Endpoint): Endpoints {
  if (current.start && current.end) return { start: clicked, end: null };
  if (current.start) return { ...current, end: clicked };
  return { ...current, start: clicked };
}

/**
 * Keep only the part of the visible map that overlaps the study area, or null if none does.
 * The API rejects boxes wider than 0.2 degrees; the study area is smaller than that, so a clipped
 * box is always accepted, however far out the user zooms.
 */
export function clipToStudyArea([minLon, minLat, maxLon, maxLat]: Bbox): Bbox | null {
  const clipped: Bbox = [
    Math.max(minLon, STUDY_AREA[0]),
    Math.max(minLat, STUDY_AREA[1]),
    Math.min(maxLon, STUDY_AREA[2]),
    Math.min(maxLat, STUDY_AREA[3]),
  ];
  return clipped[0] < clipped[2] && clipped[1] < clipped[3] ? clipped : null;
}

interface StatusStyle {
  label: string;
  description: string;
  color: string;
  /** Each status also has its own line pattern, so color is never the only clue. */
  pattern: "solid" | "dash" | "short-dot";
}

/** How each network status looks and reads. Shared by the map layer and the legend. */
export const STATUS_STYLES: Record<NetworkStatus, StatusStyle> = {
  ok: { label: "OK", description: "no known problems", color: "#1a7f4b", pattern: "solid" },
  caution: { label: "Caution", description: "passable, but check the details", color: "#e0a100", pattern: "dash" },
  blocked: { label: "Blocked", description: "not usable for this way of traveling", color: "#c62828", pattern: "short-dot" },
};

/** Statuses in the order they are listed in the legend. */
export const STATUS_ORDER: NetworkStatus[] = ["ok", "caution", "blocked"];

const NOT_RECORDED = "Not recorded";

/**
 * Prepare network GeoJSON for ArcGIS. Its attribute fields hold only numbers and text, so the
 * notes list becomes one string, and missing tags become readable text for the popup.
 */
export function toLayerGeoJson(network: NetworkCollection) {
  return {
    type: "FeatureCollection" as const,
    features: network.features.map(({ geometry, properties }) => ({
      type: "Feature" as const,
      geometry,
      properties: {
        status: properties.status,
        statusLabel: STATUS_STYLES[properties.status].label,
        highway: properties.highway ?? NOT_RECORDED,
        footway: properties.footway ?? NOT_RECORDED,
        surface: properties.surface ?? NOT_RECORDED,
        notes: properties.notes.join("; ") || "None",
      },
    })),
  };
}
