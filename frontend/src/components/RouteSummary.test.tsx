import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { RouteProperties } from "../api/types";
import RouteSummary from "./RouteSummary";
import type { RouteState } from "./useRoute";

afterEach(cleanup);

function success(properties: Partial<RouteProperties>): RouteState {
  return {
    status: "success",
    route: {
      type: "Feature",
      geometry: { type: "LineString", coordinates: [[-89.4, 43.07], [-89.399, 43.07]] },
      properties: { profile: "wheelchair", distance_m: 273.6, est_minutes: 4.6, warnings: [], node_count: 4, ...properties },
    },
  };
}

describe("RouteSummary", () => {
  it("shows the distance, time and every warning", () => {
    render(<RouteSummary state={success({ warnings: ["curb ramp unknown", "unpaved surface"] })} />);
    expect(screen.getByRole("heading", { name: "Wheelchair route" })).toBeInTheDocument();
    expect(screen.getByText("274 m (0.17 mi)")).toBeInTheDocument();
    expect(screen.getByText("About 5 min")).toBeInTheDocument();
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(["curb ramp unknown", "unpaved surface"]);
  });

  it("uses kilometers for long routes and handles a zero-length route", () => {
    const { rerender } = render(<RouteSummary state={success({ distance_m: 1609.344, est_minutes: 26.8 })} />);
    expect(screen.getByText("1.6 km (1.00 mi)")).toBeInTheDocument();
    rerender(<RouteSummary state={success({ distance_m: 0, est_minutes: 0 })} />);
    expect(screen.getByText("0 m (0.00 mi)")).toBeInTheDocument();
    expect(screen.getByText("Less than 1 min")).toBeInTheDocument();
  });

  it("does not suggest that a walking route was checked for barriers", () => {
    render(<RouteSummary state={success({ profile: "standard" })} />);
    expect(screen.getByText(/may use stairs/)).toBeInTheDocument();
    expect(screen.queryByText(/shows no problems/)).not.toBeInTheDocument();
  });

  it("announces idle, loading and error states in one lasting live region", () => {
    const { rerender } = render(<RouteSummary state={{ status: "idle" }} />);
    const region = screen.getByRole("region", { name: "Route result" });
    expect(region).toHaveAttribute("aria-live", "polite");
    expect(region).toHaveTextContent("Choose a start and an end");
    rerender(<RouteSummary state={{ status: "loading" }} />);
    expect(region).toHaveTextContent("Finding a route…");
    expect(region).toHaveAttribute("aria-busy", "true");
    rerender(<RouteSummary state={{ status: "error", message: "The only connection uses stairs." }} />);
    expect(region).toHaveTextContent("The only connection uses stairs.");
  });
});
