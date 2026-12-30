/**
 * ArcGIS needs WebGL, which the test browser (jsdom) does not have. Small fakes stand in for its
 * classes, so these tests cover our wiring: what we draw, when we clean up, what a click does.
 */
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { NetworkCollection, RouteFeature } from "../api/types";
import { endpointFromClick } from "./mapData";
import MapView from "./MapView";

interface FakeLayer { id?: string; url?: string; graphics: { symbol: { text?: string; type: string } }[]; destroy: () => void }
interface FakeView {
  destroy: ReturnType<typeof vi.fn>;
  goTo: ReturnType<typeof vi.fn>;
  hitTest: ReturnType<typeof vi.fn>;
  openPopup: ReturnType<typeof vi.fn>;
  closePopup: ReturnType<typeof vi.fn>;
  click: (event: unknown) => Promise<void>;
}

// vi.mock calls run before the imports above; vi.hoisted makes this object available to them.
const fake = vi.hoisted(() => ({
  layers: [] as unknown[],
  view: null as unknown,
  loadFails: false,
  reportExtent: () => {},
}));

vi.mock("@arcgis/core/assets/esri/themes/light/main.css", () => ({}));
vi.mock("@arcgis/core/Map", () => ({
  default: class {
    constructor({ layers }: { layers: unknown[] }) { fake.layers = [...layers]; }
    add(layer: unknown, index: number) { fake.layers.splice(index, 0, layer); }
    remove(layer: unknown) { fake.layers = fake.layers.filter((other) => other !== layer); }
    findLayerById(id: string) { return (fake.layers as { id?: string }[]).find((layer) => layer.id === id); }
  },
}));
vi.mock("@arcgis/core/views/MapView", () => ({
  default: class {
    extent = { xmin: -89.41, ymin: 43.065, xmax: -89.39, ymax: 43.075 };
    destroy = vi.fn();
    goTo = vi.fn().mockResolvedValue(undefined);
    hitTest = vi.fn().mockResolvedValue({ results: [] });
    openPopup = vi.fn().mockResolvedValue(undefined);
    closePopup = vi.fn();
    click: unknown;
    constructor() { fake.view = this; }
    when(onReady?: () => unknown, onError?: () => void) {
      return fake.loadFails ? Promise.reject(new Error("no WebGL")).catch(onError) : Promise.resolve().then(onReady);
    }
    on(_name: string, handler: unknown) { this.click = handler; return { remove: vi.fn() }; }
  },
}));
vi.mock("@arcgis/core/layers/GraphicsLayer", () => ({
  default: class {
    graphics: unknown[] = [];
    addMany(graphics: unknown[]) { this.graphics.push(...graphics); }
    removeAll() { this.graphics = []; }
  },
}));
vi.mock("@arcgis/core/layers/GeoJSONLayer", () => ({
  default: class { destroy = vi.fn(); constructor(properties: object) { Object.assign(this, properties); } },
}));
vi.mock("@arcgis/core/Graphic", () => ({ default: class { constructor(properties: object) { Object.assign(this, properties); } } }));
vi.mock("@arcgis/core/geometry/Point", () => ({ default: class {} }));
vi.mock("@arcgis/core/geometry/Polyline", () => ({
  default: class { extent = { clone: () => ({ expand: () => "route extent" }) }; },
}));
vi.mock("@arcgis/core/geometry/support/webMercatorUtils", () => ({ webMercatorToGeographic: (extent: unknown) => extent }));
vi.mock("@arcgis/core/core/reactiveUtils", () => ({
  when: (_condition: unknown, callback: () => void) => { fake.reportExtent = callback; return { remove: vi.fn() }; },
}));

const view = () => fake.view as FakeView;
const layers = () => fake.layers as FakeLayer[];
const graphicsLayers = () => layers().filter((layer) => layer.graphics);
const networkLayer = () => layers().find((layer) => layer.id === "network");

const onMapClick = vi.fn();
const onViewChange = vi.fn();
const props = { start: null, end: null, route: null, network: null, onMapClick, onViewChange };
const clickEvent = { mapPoint: { latitude: 43.07, longitude: -89.4 } };

const network: NetworkCollection = { type: "FeatureCollection", features: [] };
function routeWith(coordinates: [number, number][]): RouteFeature {
  return {
    type: "Feature",
    geometry: { type: "LineString", coordinates },
    properties: { profile: "standard", distance_m: 0, est_minutes: 0, warnings: [], node_count: coordinates.length },
  };
}

const createObjectURL = vi.fn();
const revokeObjectURL = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  fake.loadFails = false;
  createObjectURL.mockReturnValueOnce("blob:1").mockReturnValueOnce("blob:2");
  // jsdom implements neither of these browser features.
  URL.createObjectURL = createObjectURL;
  URL.revokeObjectURL = revokeObjectURL;
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
});

afterEach(() => {
  cleanup();
  createObjectURL.mockReset();
  vi.unstubAllGlobals();
});

describe("MapView", () => {
  it("reports clicks as latitude, longitude and the visible box as degrees", async () => {
    render(<MapView {...props} />);
    await view().click(clickEvent);
    expect(onMapClick).toHaveBeenCalledWith(43.07, -89.4);
    fake.reportExtent();
    expect(onViewChange).toHaveBeenCalledWith([-89.41, 43.065, -89.39, 43.075]);
  });

  it("opens a popup for a network line, and sets a point beside it", async () => {
    render(<MapView {...props} network={network} />);
    view().hitTest.mockResolvedValueOnce({ results: [{ type: "graphic", graphic: "line" }] });
    await view().click(clickEvent);
    expect(view().openPopup).toHaveBeenCalledWith({ features: ["line"], location: clickEvent.mapPoint });
    expect(onMapClick).not.toHaveBeenCalled();
    await view().click(clickEvent);
    expect(onMapClick).toHaveBeenCalledTimes(1);
  });

  it("closes the popup when the network is hidden, but not when it reloads after a pan", () => {
    const { rerender } = render(<MapView {...props} network={network} />);
    rerender(<MapView {...props} network={{ ...network }} />);
    expect(view().closePopup).not.toHaveBeenCalled();
    rerender(<MapView {...props} network={null} />);
    expect(view().closePopup).toHaveBeenCalledTimes(1);
  });

  it("draws lettered markers for the start and end", () => {
    const { rerender } = render(<MapView {...props} />);
    const letters = () => graphicsLayers()[1].graphics.flatMap((graphic) => graphic.symbol.text ?? []);
    rerender(<MapView {...props} start={endpointFromClick(1, 1)} end={endpointFromClick(2, 2)} />);
    expect(letters()).toEqual(["A", "B"]);
    rerender(<MapView {...props} end={endpointFromClick(2, 2)} />);
    expect(letters()).toEqual(["B"]);
  });

  it("draws and zooms to a route without animation when reduced motion is requested, then clears it", async () => {
    const { rerender } = render(<MapView {...props} />);
    await act(async () => rerender(<MapView {...props} route={routeWith([[-89.4, 43.07], [-89.399, 43.07]])} />));
    expect(graphicsLayers()[0].graphics).toHaveLength(2);
    expect(view().goTo).toHaveBeenCalledWith("route extent", { animate: false });
    rerender(<MapView {...props} />);
    expect(graphicsLayers()[0].graphics).toHaveLength(0);
  });

  it("draws nothing for a one-coordinate route", async () => {
    await act(async () => { render(<MapView {...props} route={routeWith([[-89.4, 43.07]])} />); });
    expect(graphicsLayers()[0].graphics).toHaveLength(0);
    expect(view().goTo).not.toHaveBeenCalled();
  });

  it("keeps the network at the bottom, and replaces and frees it when the data changes", () => {
    const { rerender } = render(<MapView {...props} network={network} />);
    const first = networkLayer();
    expect(layers()[0]).toBe(first);
    expect(first?.url).toBe("blob:1");
    rerender(<MapView {...props} network={{ ...network }} />);
    expect(networkLayer()?.url).toBe("blob:2");
    expect(first?.destroy).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:1");
    rerender(<MapView {...props} />);
    expect(networkLayer()).toBeUndefined();
  });

  it("destroys the map when it is removed from the page", () => {
    const { unmount } = render(<MapView {...props} />);
    unmount();
    expect(view().destroy).toHaveBeenCalledTimes(1);
  });

  it("points to the search boxes when the map cannot load", async () => {
    fake.loadFails = true;
    render(<MapView {...props} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/search boxes/);
  });
});
