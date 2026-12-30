import type { ApiErrorBody, AskResponse, NetworkCollection, Place, Profile, RouteFeature } from "./types";

/** Error returned when an API request fails or its response cannot be read. */
export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as Partial<ApiErrorBody> & { message?: string };
      if (body.error) message = body.error;
      else if (body.message) message = body.message;
      else if (response.status === 429) message = "Too many requests. Please try again later.";
    } catch {
      // Use a clear message when a rate-limit response has no readable JSON body.
      if (response.status === 429) message = "Too many requests. Please try again later.";
    }
    throw new ApiError(message, response.status);
  }
  return (await response.json()) as T;
}

/** Search for places using the backend's substring and fuzzy matching. */
export function searchPlaces(query: string): Promise<Place[]> {
  return request(`/api/places?q=${encodeURIComponent(query)}`);
}

/** Request a route between coordinates or place IDs. */
export function getRoute(options: {
  profile?: Profile;
  from?: string;
  to?: string;
  fromPlace?: number;
  toPlace?: number;
}): Promise<RouteFeature> {
  const params = new URLSearchParams();
  if (options.from !== undefined) params.set("from", options.from);
  if (options.to !== undefined) params.set("to", options.to);
  if (options.fromPlace !== undefined) params.set("fromPlace", String(options.fromPlace));
  if (options.toPlace !== undefined) params.set("toPlace", String(options.toPlace));
  if (options.profile !== undefined) params.set("profile", options.profile);
  return request(`/api/route?${params.toString()}`);
}

/** Load accessibility status for the visible network bounding box. */
export function getNetwork(bbox: [number, number, number, number], profile: Profile): Promise<NetworkCollection> {
  const params = new URLSearchParams({ bbox: bbox.join(","), profile });
  return request(`/api/network?${params.toString()}`);
}

/** Ask the natural language endpoint to extract a walking route request. */
export function askForRoute(text: string): Promise<AskResponse> {
  return request("/api/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}
