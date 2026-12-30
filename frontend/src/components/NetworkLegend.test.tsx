import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import NetworkLegend from "./NetworkLegend";

afterEach(cleanup);

describe("NetworkLegend", () => {
  it("explains every status in words, only while the network is shown", () => {
    const props = { onToggle: vi.fn(), loading: false, error: null };
    const { rerender } = render(<NetworkLegend shown={false} {...props} />);
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
    rerender(<NetworkLegend shown {...props} />);
    const items = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(items).toEqual([expect.stringMatching(/^OK:/), expect.stringMatching(/^Caution:/), expect.stringMatching(/^Blocked:/)]);
  });

  it("reports the toggle, loading and errors", async () => {
    const onToggle = vi.fn();
    const { rerender } = render(<NetworkLegend shown={false} onToggle={onToggle} loading={false} error={null} />);
    await userEvent.click(screen.getByRole("checkbox", { name: "Show network" }));
    expect(onToggle).toHaveBeenCalledWith(true);
    rerender(<NetworkLegend shown onToggle={onToggle} loading error={null} />);
    expect(screen.getByText("Loading network…")).toBeInTheDocument();
    rerender(<NetworkLegend shown onToggle={onToggle} loading={false} error="Graph not loaded" />);
    expect(screen.getByText(/Graph not loaded/)).toBeInTheDocument();
  });
});
