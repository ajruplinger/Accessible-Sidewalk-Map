import { afterEach, describe, expect, it, vi } from "vitest";
import { askForRoute, getNetwork, getRoute, searchPlaces } from "./client";
import type { Place } from "./types";

afterEach(() => vi.unstubAllGlobals());

describe("API client", () => {
  it("encodes place search terms and returns the place list", async () => {
    const places: Place[] = [{ id: 1, name: "Memorial Union", lat: 43.07, lon: -89.4 }];
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(places), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(searchPlaces("Memorial & Union")).resolves.toEqual(places);
    expect(fetchMock).toHaveBeenCalledWith("/api/places?q=Memorial%20%26%20Union", undefined);
  });

  it("builds route parameters for a place route", async () => {
    const route = { type: "Feature", geometry: { type: "LineString", coordinates: [[-89.4, 43.07]] }, properties: { profile: "standard", distance_m: 0, est_minutes: 0, warnings: [], node_count: 1 } };
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(route), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await getRoute({ fromPlace: 1, toPlace: 2, profile: "wheelchair" });
    expect(fetchMock).toHaveBeenCalledWith("/api/route?fromPlace=1&toPlace=2&profile=wheelchair", undefined);
  });

  it("serializes network bounds and ask request bodies", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(new Response(JSON.stringify({ type: "FeatureCollection", features: [] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ type: "error", message: "No route" }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await getNetwork([-89.43, 43.06, -89.37, 43.08], "standard");
    await askForRoute("route to the Union");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/network?bbox=-89.43%2C43.06%2C-89.37%2C43.08&profile=standard");
    expect(fetchMock.mock.calls[1]).toEqual(["/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: "route to the Union" }) }]);
  });

  it("throws a readable ApiError for API error responses", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ error: "Outside mapped area" }), { status: 400 })));

    await expect(searchPlaces("x")).rejects.toMatchObject({ message: "Outside mapped area", status: 400 });
  });

  it("exposes the ask endpoint's rate-limit message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ type: "error", message: "Please wait before asking again." }), { status: 429 })));

    await expect(askForRoute("route to the Union")).rejects.toMatchObject({
      message: "Please wait before asking again.",
      status: 429,
    });
  });

  it("shows a useful message when a rate-limit response has no message", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 429 })));

    await expect(askForRoute("route to the Union")).rejects.toMatchObject({
      message: "Too many requests. Please try again later.",
      status: 429,
    });
  });
});
