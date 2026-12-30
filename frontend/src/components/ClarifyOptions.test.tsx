import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ClarifyQuestion, Place } from "../api/types";
import ClarifyOptions from "./ClarifyOptions";

const memorialUnion: Place = { id: 2, name: "Memorial Union", lat: 43.076, lon: -89.4 };
const unionSouth: Place = { id: 3, name: "Union South", lat: 43.072, lon: -89.408 };
const question: ClarifyQuestion = {
  field: "to",
  question: 'Which place did you mean by "the Union"?',
  options: [memorialUnion, unionSouth],
};

describe("ClarifyOptions", () => {
  it("names the end of the trip and offers every option as a button", async () => {
    const onChoose = vi.fn();
    render(<ClarifyOptions question={question} takeFocus={false} onChoose={onChoose} />);
    expect(screen.getByRole("group", { name: 'End (B): Which place did you mean by "the Union"?' })).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((button) => button.textContent)).toEqual(["Memorial Union", "Union South"]);
    expect(onChoose).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Union South" }));
    expect(onChoose.mock.calls).toEqual([[unionSouth]]);
  });

  it("waits for a click even when there is only one option", () => {
    const onChoose = vi.fn();
    render(<ClarifyOptions question={{ ...question, options: [unionSouth] }} takeFocus={false} onChoose={onChoose} />);
    expect(screen.getByRole("button", { name: "Union South" })).toBeInTheDocument();
    expect(onChoose).not.toHaveBeenCalled();
  });

  it("takes keyboard focus only when told to", () => {
    const { rerender } = render(<ClarifyOptions question={question} takeFocus={false} onChoose={vi.fn()} />);
    expect(document.body).toHaveFocus();
    rerender(<ClarifyOptions question={{ ...question, field: "from" }} takeFocus onChoose={vi.fn()} />);
    expect(screen.getByText(/Which place did you mean/)).toHaveFocus();
  });
});
