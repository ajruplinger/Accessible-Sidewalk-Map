import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, searchPlaces } from "../api/client";
import type { Place } from "../api/types";
import { type Endpoint, endpointFromClick, endpointFromPlace } from "./mapData";
import PlaceSearch from "./PlaceSearch";

// Keep the real ApiError class, and replace only the function that would use the network.
vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  searchPlaces: vi.fn(),
}));
const searchMock = vi.mocked(searchPlaces);

const memorialUnion: Place = { id: 2, name: "Memorial Union", lat: 43.076, lon: -89.4 };
const unionSouth: Place = { id: 3, name: "Union South", lat: 43.072, lon: -89.408 };

const onChange = vi.fn();

/** Stand in for App, which owns the value. */
function Harness({ initial = null }: { initial?: Endpoint | null }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <PlaceSearch label="Start (A)" value={value} onChange={(next) => { onChange(next); setValue(next); }} />
      <button onClick={() => setValue(endpointFromClick(43.07, -89.4))}>Map click</button>
    </>
  );
}

const input = () => screen.getByRole("combobox", { name: "Start (A)" });
const type = (text: string) => fireEvent.change(input(), { target: { value: text } });
/** Move the fake clock and let promises settle. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  searchMock.mockReset().mockResolvedValue([memorialUnion, unionSouth]);
  onChange.mockReset();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("PlaceSearch", () => {
  it("sends one request, 200 ms after the last key press", async () => {
    render(<Harness />);
    type("un");
    await wait(150);
    type("union ");
    await wait(199);
    expect(searchMock).not.toHaveBeenCalled();
    await wait(1);
    expect(searchMock.mock.calls).toEqual([["union"]]);
    expect(screen.getAllByRole("option")).toHaveLength(2);
  });

  it("does not search for fewer than two characters", async () => {
    render(<Harness />);
    type("u ");
    await wait(500);
    expect(searchMock).not.toHaveBeenCalled();
  });

  it("selects a clicked suggestion without searching for its name", async () => {
    render(<Harness />);
    type("union");
    await wait(200);
    fireEvent.click(screen.getByRole("option", { name: "Union South" }));
    await wait(500);
    expect(onChange).toHaveBeenCalledWith(endpointFromPlace(unionSouth));
    expect(input()).toHaveValue("Union South");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(searchMock).toHaveBeenCalledTimes(1);
  });

  it("can be operated with the keyboard alone", async () => {
    render(<Harness />);
    type("union");
    await wait(200);
    expect(input()).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(input(), { key: "ArrowDown" });
    const first = screen.getByRole("option", { name: "Memorial Union" });
    expect(first).toHaveAttribute("aria-selected", "true");
    expect(input()).toHaveAttribute("aria-activedescendant", first.id);
    fireEvent.keyDown(input(), { key: "ArrowUp" }); // Wraps round to the last option.
    fireEvent.keyDown(input(), { key: "Enter" });
    expect(onChange).toHaveBeenCalledWith(endpointFromPlace(unionSouth));
  });

  it("closes on Escape and reopens with an arrow key", async () => {
    render(<Harness />);
    type("union");
    await wait(200);
    fireEvent.keyDown(input(), { key: "Escape" });
    expect(input()).toHaveAttribute("aria-expanded", "false");
    fireEvent.keyDown(input(), { key: "ArrowDown" });
    expect(input()).toHaveAttribute("aria-expanded", "true");
  });

  it("ignores a slow answer to an earlier search", async () => {
    let answerFirst: (places: Place[]) => void = () => {};
    searchMock.mockReturnValueOnce(new Promise((resolve) => { answerFirst = resolve; })).mockResolvedValueOnce([unionSouth]);
    render(<Harness />);
    type("memorial");
    await wait(200);
    type("south");
    await wait(200);
    answerFirst([memorialUnion]);
    await wait(0);
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual(["Union South"]);
  });

  it("shows searching, empty and error messages", async () => {
    render(<Harness />);
    searchMock.mockResolvedValueOnce([]);
    type("hogwarts");
    expect(screen.getByText("Searching…")).toBeInTheDocument();
    await wait(200);
    expect(screen.getByText(/No places found/)).toBeInTheDocument();
    searchMock.mockRejectedValueOnce(new ApiError("Database is down", 503));
    type("bascom");
    await wait(200);
    expect(screen.getByText("Database is down")).toBeInTheDocument();
    searchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    type("bascom hall");
    await wait(200);
    expect(screen.getByText(/Could not reach the server/)).toBeInTheDocument();
  });

  it("shows a value chosen on the map without searching for it", async () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "Map click" }));
    await wait(500);
    expect(input()).toHaveValue("Map point 43.07000, -89.40000");
    expect(searchMock).not.toHaveBeenCalled();
  });

  it("restores the chosen name after an abandoned edit, and clears when emptied", async () => {
    render(<Harness initial={endpointFromPlace(memorialUnion)} />);
    type("Memorial Un");
    fireEvent.blur(input());
    expect(input()).toHaveValue("Memorial Union");
    expect(onChange).not.toHaveBeenCalled();
    type("");
    expect(onChange).toHaveBeenCalledWith(null);
    expect(input()).toHaveValue("");
  });
});
