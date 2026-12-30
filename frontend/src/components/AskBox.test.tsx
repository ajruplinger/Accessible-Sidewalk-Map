/** AskBox tests with a fake askForRoute, covering every answer in PLAN.md §9. */
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, askForRoute } from "../api/client";
import type { AskClarifyResponse, AskResponse, AskRouteResponse, ClarifyQuestion, Place, Profile } from "../api/types";
import AskBox from "./AskBox";
import { type Endpoints, endpointFromPlace } from "./mapData";

// Keep the real ApiError class, and replace only the function that would use the network.
vi.mock("../api/client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api/client")>()),
  askForRoute: vi.fn(),
}));
const askMock = vi.mocked(askForRoute);

const library: Place = { id: 1, name: "Helen C. White Hall", lat: 43.0767, lon: -89.4013 };
const memorialUnion: Place = { id: 2, name: "Memorial Union", lat: 43.076, lon: -89.4 };
const unionSouth: Place = { id: 3, name: "Union South", lat: 43.072, lon: -89.408 };

const whichUnion = (field: "from" | "to"): ClarifyQuestion => ({
  field,
  question: 'Which place did you mean by "the Union"?',
  options: [memorialUnion, unionSouth],
});

/** Build a clarify answer the way the API does: the first question is repeated at the top level. */
function clarify(questions: ClarifyQuestion[], from: Place | null, to: Place | null, profile: Profile): AskClarifyResponse {
  const { question, options } = questions[0];
  return { type: "clarify", question, options, questions, from, to, profile };
}

const routeAnswer: AskRouteResponse = {
  type: "route",
  from: library,
  to: unionSouth,
  profile: "wheelchair",
  route: {
    type: "Feature",
    geometry: { type: "LineString", coordinates: [[-89.4013, 43.0767], [-89.408, 43.072]] },
    properties: { profile: "wheelchair", distance_m: 900, est_minutes: 15, warnings: [], node_count: 2 },
  },
};

const onTrip = vi.fn();

/** Stand in for App, which owns the trip. */
function Harness() {
  const [endpoints, setEndpoints] = useState<Endpoints>({ start: null, end: null });
  const [profile, setProfile] = useState<Profile>("standard");
  return (
    <>
      <AskBox
        endpoints={endpoints}
        profile={profile}
        onTrip={(nextEndpoints, nextProfile) => {
          onTrip(nextEndpoints, nextProfile);
          setEndpoints(nextEndpoints);
          setProfile(nextProfile);
        }}
      />
      <button onClick={() => setProfile("wheelchair")}>Change trip by hand</button>
    </>
  );
}

const askButton = () => screen.getByRole("button", { name: "Ask" });

/** Render the box, type a question and press Enter. */
async function ask(text = "a question") {
  const user = userEvent.setup();
  render(<Harness />);
  await user.type(screen.getByRole("textbox", { name: "Ask for a route" }), `${text}{Enter}`);
  return user;
}

/** Make the next request wait until the test answers it. */
function holdAnswer() {
  let answer: (response: AskResponse) => void = () => {};
  askMock.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  return (response: AskResponse) => act(async () => answer(response));
}

beforeEach(() => {
  askMock.mockReset();
  onTrip.mockReset();
});

describe("AskBox", () => {
  it("hands over the trip when the API understood both ends", async () => {
    askMock.mockResolvedValue(routeAnswer);
    await ask("  wheelchair route from College Library to Union South ");
    expect(askMock.mock.calls).toEqual([["wheelchair route from College Library to Union South"]]);
    expect(onTrip.mock.calls).toEqual([
      [{ start: endpointFromPlace(library), end: endpointFromPlace(unionSouth) }, "wheelchair"],
    ]);
  });

  it("asks which place was meant and keeps the end and profile that are already known", async () => {
    askMock.mockResolvedValue(clarify([whichUnion("to")], library, null, "wheelchair"));
    const user = await ask();
    expect(await screen.findByRole("group", { name: /End \(B\): Which place/ })).toBeInTheDocument();
    expect(onTrip).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Memorial Union" }));
    expect(onTrip.mock.calls).toEqual([
      [{ start: endpointFromPlace(library), end: endpointFromPlace(memorialUnion) }, "wheelchair"],
    ]);
    expect(screen.queryByRole("group")).not.toBeInTheDocument();
    expect(askMock).toHaveBeenCalledTimes(1);
  });

  it("asks about each end in turn, using only the keyboard", async () => {
    askMock.mockResolvedValue(clarify([whichUnion("from"), whichUnion("to")], null, null, "standard"));
    const user = await ask();
    expect(await screen.findByRole("group", { name: /Start \(A\)/ })).toBeInTheDocument();
    await user.tab(); // The Ask button.
    await user.tab();
    expect(screen.getByRole("button", { name: "Memorial Union" })).toHaveFocus();
    await user.keyboard("{Enter}");

    expect(screen.getByRole("group", { name: /End \(B\)/ })).toBeInTheDocument();
    expect(screen.getByText(/Which place did you mean/)).toHaveFocus();
    expect(onTrip).not.toHaveBeenCalled();
    await user.tab();
    await user.tab();
    expect(screen.getByRole("button", { name: "Union South" })).toHaveFocus();
    await user.keyboard("{Enter}");

    expect(onTrip.mock.calls).toEqual([
      [{ start: endpointFromPlace(memorialUnion), end: endpointFromPlace(unionSouth) }, "standard"],
    ]);
    expect(askButton()).toHaveFocus();
  });

  it("shows the API's error message and keeps the question so it can be corrected", async () => {
    askMock.mockResolvedValue({ type: "error", message: 'I couldn\'t find a place called "Hogwarts".' });
    await ask("route to Hogwarts");
    expect(await screen.findByText('I couldn\'t find a place called "Hogwarts".')).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveValue("route to Hogwarts");
    expect(onTrip).not.toHaveBeenCalled();
  });

  it("explains a rate limit (429) and a lost connection", async () => {
    askMock.mockRejectedValueOnce(new ApiError("Too many questions. Please wait a minute.", 429));
    const user = await ask();
    expect(await screen.findByText("Too many questions. Please wait a minute.")).toBeInTheDocument();
    askMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await user.click(askButton());
    expect(await screen.findByText(/Could not reach the server/)).toBeInTheDocument();
  });

  it("does not send a blank question", async () => {
    await ask("   ");
    expect(screen.getByText("Type where you want to go first.")).toBeInTheDocument();
    expect(askMock).not.toHaveBeenCalled();
  });

  it("shows progress and ignores a second submit while waiting", async () => {
    const answer = holdAnswer();
    const user = await ask();
    expect(screen.getByText("Working out your trip…")).toBeInTheDocument();
    expect(askButton()).toHaveAttribute("aria-disabled", "true");
    await user.click(askButton());
    expect(askMock).toHaveBeenCalledTimes(1);
    await answer(routeAnswer);
    expect(screen.queryByText("Working out your trip…")).not.toBeInTheDocument();
    expect(askButton()).toHaveAttribute("aria-disabled", "false");
  });

  it("drops a late answer when the user has changed the trip by hand", async () => {
    const answer = holdAnswer();
    const user = await ask();
    await user.click(screen.getByRole("button", { name: "Change trip by hand" }));
    expect(screen.getByText(/Question canceled because you changed the trip/)).toBeInTheDocument();
    await answer(routeAnswer);
    expect(onTrip).not.toHaveBeenCalled();
  });

  it("closes an open question when the user changes the trip by hand", async () => {
    askMock.mockResolvedValue(clarify([whichUnion("to")], library, null, "standard"));
    const user = await ask();
    await screen.findByRole("group");
    await user.click(screen.getByRole("button", { name: "Change trip by hand" }));
    expect(screen.queryByRole("group")).not.toBeInTheDocument();
    expect(screen.getByText(/Question canceled/)).toBeInTheDocument();
  });

  it("asks the user to retry if the API leaves an end out without a question", async () => {
    askMock.mockResolvedValue({ ...clarify([whichUnion("to")], library, null, "standard"), questions: [] });
    await ask();
    expect(await screen.findByText(/Please ask again/)).toBeInTheDocument();
    expect(onTrip).not.toHaveBeenCalled();
  });
});
