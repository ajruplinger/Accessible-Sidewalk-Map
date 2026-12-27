/** Data returned for a named place in the API. */
export interface Place {
  id: number;
  name: string;
  lat: number;
  lon: number;
}

export type Profile = "standard" | "wheelchair";
export type NetworkStatus = "ok" | "caution" | "blocked";

export interface RouteProperties {
  profile: Profile;
  distance_m: number;
  est_minutes: number;
  warnings: string[];
  node_count: number;
}

export interface RouteFeature {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: RouteProperties;
}

export interface NetworkProperties {
  id: number;
  status: NetworkStatus;
  highway: string | null;
  footway: string | null;
  surface: string | null;
  notes: string[];
}

export interface NetworkFeature {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: NetworkProperties;
}

export interface NetworkCollection {
  type: "FeatureCollection";
  features: NetworkFeature[];
}

export interface AskRouteResponse {
  type: "route";
  from: Place;
  to: Place;
  profile: Profile;
  route: RouteFeature;
}

export interface ClarifyQuestion {
  field: "from" | "to";
  question: string;
  options: Place[];
}

export interface AskClarifyResponse {
  type: "clarify";
  question: string;
  options: Place[];
  questions: ClarifyQuestion[];
  from: Place | null;
  to: Place | null;
  profile: Profile;
}

export interface AskErrorResponse {
  type: "error";
  message: string;
}

export type AskResponse = AskRouteResponse | AskClarifyResponse | AskErrorResponse;

export interface ApiErrorBody {
  error: string;
}
