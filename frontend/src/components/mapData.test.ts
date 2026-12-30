import { describe, expect, it } from "vitest";
import type { NetworkCollection } from "../api/types";
import { addClickedPoint, clipToStudyArea, endpointFromClick, endpointFromPlace, STUDY_AREA, toLayerGeoJson } from "./mapData";

const a = endpointFromClick(43.07, -89.4);
const b = endpointFromClick(43.071, -89.399);
const c = endpointFromClick(43.072, -89.398);

describe("addClickedPoint", () => {
  it("sets the start, then the end, then begins again", () => {
    const first = addClickedPoint({ start: null, end: null }, a);
    expect(first).toEqual({ start: a, end: null });
    const second = addClickedPoint(first, b);
    expect(second).toEqual({ start: a, end: b });
    expect(addClickedPoint(second, c)).toEqual({ start: c, end: null });
  });

  it("fills a missing start and keeps an end that was already chosen", () => {
    expect(addClickedPoint({ start: null, end: b }, a)).toEqual({ start: a, end: b });
  });
});

describe("endpoints", () => {
  it("keeps the place id for places and has none for clicked points", () => {
    expect(endpointFromPlace({ id: 7, name: "Bascom Hall", lat: 43.07, lon: -89.4 })).toEqual({
      label: "Bascom Hall", lat: 43.07, lon: -89.4, placeId: 7,
    });
    expect(a).toEqual({ label: "Map point 43.07000, -89.40000", lat: 43.07, lon: -89.4 });
  });
});

describe("clipToStudyArea", () => {
  it("leaves a box inside the study area alone", () => {
    expect(clipToStudyArea([-89.41, 43.065, -89.39, 43.075])).toEqual([-89.41, 43.065, -89.39, 43.075]);
  });

  it("clips a zoomed-out box to the study area", () => {
    expect(clipToStudyArea([-100, 30, -80, 50])).toEqual(STUDY_AREA);
  });

  it("returns null when the map shows somewhere else", () => {
    expect(clipToStudyArea([-88, 43.06, -87.9, 43.08])).toBeNull();
    expect(clipToStudyArea([-89.42, 44, -89.4, 44.1])).toBeNull();
  });
});

describe("toLayerGeoJson", () => {
  it("joins notes, labels the status and explains missing tags", () => {
    const geometry = { type: "LineString" as const, coordinates: [[-89.4, 43.07], [-89.399, 43.07]] as [number, number][] };
    const network: NetworkCollection = {
      type: "FeatureCollection",
      features: [
        { type: "Feature", geometry, properties: { id: 1, status: "caution", highway: "footway", footway: null, surface: "gravel", notes: ["unpaved surface", "curb ramp unknown"] } },
        { type: "Feature", geometry, properties: { id: 2, status: "ok", highway: null, footway: null, surface: null, notes: [] } },
      ],
    };
    const [first, second] = toLayerGeoJson(network).features;
    expect(first.geometry).toBe(geometry);
    expect(first.properties).toEqual({
      status: "caution", statusLabel: "Caution", highway: "footway", footway: "Not recorded", surface: "gravel",
      notes: "unpaved surface; curb ramp unknown",
    });
    expect(second.properties).toMatchObject({ statusLabel: "OK", highway: "Not recorded", notes: "None" });
  });
});
