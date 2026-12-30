/** Whole-page tests: everything is real except the network (fake fetch) and the map (fake buttons). */
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { NetworkCollection, RouteFeature } from "./api/types";
import App from "./App";
import type { Bbox } from "./components/mapData";

interface FakeMapProps {
  route: RouteFeature | null;
  network: NetworkCollection | null;
  onMapClick: (lat: number, lon: number) => void;
  onViewChange: (bbox: Bbox) => void;
}

vi.mock("./components/MapView", () => ({
  default: ({ route, network, onMapClick, onViewChange }: FakeMapProps) => (
    <div>
      <button onClick={() => onMapClick(43.07, -89.4)}>Click map west</button>
      <button onClick={() => onMapClick(43.071, -89.398)}>Click map east</button>
      <button onClick={() => onViewChange([-89.41, 43.065, -89.39, 43.075])}>Move map</button>
      <p data-testid="map-route">{route?.properties.profile ?? "none"}</p>
      <p data-testid="map-network">{network ? network.features.length : "none"}</p>
    </div>
  ),
}));

const places = [
  { id: 1, name: "Helen C. White Hall", lat: 43.0767, lon: -89.4013 },
  { id: 4, name: "Bascom Hall", lat: 43.0753, lon: -89.4041 },
];

function reply(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

/** Answer like the API in PLAN.md §9. */
function fakeApi(path: string): Response {
  const url = new URL(path, "http://test");
  const profile = url.searchParams.get("profile");
  switch (url.pathname) {
    case "/api/places": {
      const query = url.searchParams.get("q")!.toLowerCase();
      return reply(places.filter(({ name }) => name.toLowerCase().includes(query)));
    }
    case "/api/route":
      return reply({
        type: "Feature",
        geometry: { type: "LineString", coordinates: [[-89.4, 43.07], [-89.398, 43.071]] },
        properties: {
          profile, node_count: 2, distance_m: 200, est_minutes: 3,
          warnings: profile === "wheelchair" ? ["curb ramp unknown"] : [],
        },
      });
    case "/api/network":
      return reply({ type: "FeatureCollection", features: [] });
    case "/api/ask":
      // As if the user had asked for a wheelchair route from College Library to "the hall".
      return reply({
        type: "clarify", question: "Which hall?", options: places,
        questions: [{ field: "to", question: "Which hall?", options: places }],
        from: places[0], to: null, profile: "wheelchair",
      });
    default:
      return reply({ error: "Not found" }, 404);
  }
}

const fetchMock = vi.fn();
/** Every request made so far to one endpoint. */
const requests = (endpoint: string) =>
  fetchMock.mock.calls.map(([path]) => path as string).filter((path) => path.startsWith(`/api/${endpoint}`));

beforeEach(() => {
  fetchMock.mockReset().mockImplementation((path: string) => Promise.resolve(fakeApi(path)));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function clickBothPoints(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Click map west" }));
  await user.click(screen.getByRole("button", { name: "Click map east" }));
}

describe("App", () => {
  it("routes after two map clicks, sending coordinates as lat,lon", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "Click map west" }));
    expect(requests("route")).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Click map east" }));
    expect(await screen.findByRole("heading", { name: "Walking route" })).toBeInTheDocument();
    expect(requests("route")).toEqual(["/api/route?from=43.070000%2C-89.400000&to=43.071000%2C-89.398000&profile=standard"]);
    expect(screen.getByTestId("map-route")).toHaveTextContent("standard");
  });

  it("routes between two searched places by their ids", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByRole("combobox", { name: "Start (A)" }), "helen");
    await user.click(await screen.findByRole("option", { name: "Helen C. White Hall" }));
    await user.type(screen.getByRole("combobox", { name: "End (B)" }), "bascom");
    await user.click(await screen.findByRole("option", { name: "Bascom Hall" }));
    expect(await screen.findByRole("heading", { name: "Walking route" })).toBeInTheDocument();
    expect(requests("route")).toEqual(["/api/route?fromPlace=1&toPlace=4&profile=standard"]);
  });

  it("plans an asked trip after one clarification, with one ask and one route request", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.type(screen.getByRole("textbox", { name: "Ask for a route" }), "wheelchair route{Enter}");
    await user.click(await screen.findByRole("button", { name: "Bascom Hall" }));
    expect(await screen.findByRole("heading", { name: "Wheelchair route" })).toBeInTheDocument();
    expect(requests("ask")).toHaveLength(1);
    expect(requests("route")).toEqual(["/api/route?fromPlace=1&toPlace=4&profile=wheelchair"]);
    expect(screen.getByRole("combobox", { name: "Start (A)" })).toHaveValue("Helen C. White Hall");
    expect(screen.getByRole("combobox", { name: "End (B)" })).toHaveValue("Bascom Hall");
    expect(screen.getByRole("radio", { name: "Wheelchair" })).toBeChecked();
  });

  it("starts a new trip on the third click", async () => {
    const user = userEvent.setup();
    render(<App />);
    await clickBothPoints(user);
    await screen.findByRole("heading", { name: "Walking route" });
    await user.click(screen.getByRole("button", { name: "Click map east" }));
    expect(screen.getByRole("combobox", { name: "Start (A)" })).toHaveValue("Map point 43.07100, -89.39800");
    expect(screen.getByRole("combobox", { name: "End (B)" })).toHaveValue("");
    expect(screen.getByTestId("map-route")).toHaveTextContent("none");
  });

  it("re-routes and reloads the network when the profile changes", async () => {
    const user = userEvent.setup();
    render(<App />);
    await clickBothPoints(user);
    await user.click(screen.getByRole("button", { name: "Move map" }));
    await user.click(screen.getByRole("checkbox", { name: "Show network" }));
    await waitFor(() => expect(screen.getByTestId("map-network")).toHaveTextContent("0"));
    await user.click(screen.getByRole("radio", { name: "Wheelchair" }));
    expect(await screen.findByText("curb ramp unknown")).toBeInTheDocument();
    expect(requests("route").at(-1)).toContain("profile=wheelchair");
    expect(requests("network")).toEqual([
      "/api/network?bbox=-89.41%2C43.065%2C-89.39%2C43.075&profile=standard",
      "/api/network?bbox=-89.41%2C43.065%2C-89.39%2C43.075&profile=wheelchair",
    ]);
    await user.click(screen.getByRole("checkbox", { name: "Show network" }));
    expect(screen.getByTestId("map-network")).toHaveTextContent("none");
  });

  it("does not reload the network when the map settles without moving", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(await screen.findByRole("button", { name: "Move map" }));
    await user.click(screen.getByRole("checkbox", { name: "Show network" }));
    await waitFor(() => expect(screen.getByTestId("map-network")).toHaveTextContent("0"));
    await user.click(screen.getByRole("button", { name: "Move map" }));
    expect(requests("network")).toHaveLength(1);
  });

  it("ignores a slow walking answer that arrives after the wheelchair one", async () => {
    const user = userEvent.setup();
    let answerWalking = () => {};
    fetchMock.mockImplementationOnce((path: string) => new Promise((resolve) => {
      answerWalking = () => resolve(fakeApi(path));
    }));
    render(<App />);
    await clickBothPoints(user);
    expect(screen.getByText("Finding a route…")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Wheelchair" }));
    await screen.findByRole("heading", { name: "Wheelchair route" });
    answerWalking();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByRole("heading", { name: "Wheelchair route" })).toBeInTheDocument();
    expect(screen.getByTestId("map-route")).toHaveTextContent("wheelchair");
  });

  it("shows route and network errors inline", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation((path: string) => Promise.resolve(
      path.startsWith("/api/route")
        ? reply({ error: "No wheelchair-accessible path found. The only connection uses stairs." }, 404)
        : reply({ error: "The network is not loaded." }, 503),
    ));
    render(<App />);
    await clickBothPoints(user);
    expect(await screen.findByText(/The only connection uses stairs/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Move map" }));
    await user.click(screen.getByRole("checkbox", { name: "Show network" }));
    expect(await screen.findByText(/The network is not loaded/)).toBeInTheDocument();
  });
});
