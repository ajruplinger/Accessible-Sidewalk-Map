import { useEffect, useId, useState } from "react";
import type { KeyboardEvent } from "react";
import { searchPlaces } from "../api/client";
import type { Place } from "../api/types";
import { errorMessage } from "./errorMessage";
import { type Endpoint, endpointFromPlace } from "./mapData";

const DEBOUNCE_MS = 200;
// The API answers 400 outside these limits.
const MIN_QUERY_LENGTH = 2;
const MAX_QUERY_LENGTH = 100;

type SearchState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; places: Place[] }
  | { status: "error"; message: string };

const IDLE: SearchState = { status: "idle" };

interface PlaceSearchProps {
  label: string;
  value: Endpoint | null;
  onChange: (value: Endpoint | null) => void;
}

/**
 * A text box that suggests places while the user types.
 *
 * It follows the ARIA "combobox" pattern: keyboard focus stays in the text box, the arrow keys move
 * a highlight through the list, and aria-activedescendant tells screen readers which option it is on.
 */
export default function PlaceSearch({ label, value, onChange }: PlaceSearchProps) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? "");
  // What to search for. Separate from text, so filling the box from a map click does not search.
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState<SearchState>(IDLE);
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const places = search.status === "success" ? search.places : [];
  const listVisible = open && places.length > 0;

  // The value can also change from outside, for example through a map click.
  useEffect(() => {
    setText(value?.label ?? "");
    setQuery("");
    setOpen(false);
  }, [value]);

  // Debounce: every key press cancels the previous timer, so only a 200 ms pause sends a request.
  useEffect(() => {
    setActiveIndex(-1);
    if (query.length < MIN_QUERY_LENGTH) {
      setSearch(IDLE);
      return;
    }
    let current = true;
    setSearch({ status: "loading" });
    const timer = setTimeout(() => {
      searchPlaces(query)
        .then((found) => {
          if (current) setSearch({ status: "success", places: found });
        })
        .catch((error: unknown) => {
          if (current) setSearch({ status: "error", message: errorMessage(error) });
        });
    }, DEBOUNCE_MS);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query]);

  function handleType(typed: string) {
    setText(typed);
    setQuery(typed.trim());
    setOpen(true);
    if (typed === "" && value) onChange(null);
  }

  function choose(place: Place) {
    // Set the text here too: choosing the place that is already selected must still tidy the box.
    setText(place.name);
    setQuery("");
    setOpen(false);
    onChange(endpointFromPlace(place));
  }

  function handleBlur() {
    setOpen(false);
    // Leaving half-typed text next to an existing choice would misreport what is being routed.
    if (value) {
      setText(value.label);
      setQuery("");
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "Escape") {
      setOpen(false);
    } else if (places.length > 0 && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault(); // Otherwise the text cursor jumps to the start or end.
      const last = places.length - 1;
      if (!open) setOpen(true);
      if (event.key === "ArrowDown") setActiveIndex(activeIndex >= last ? 0 : activeIndex + 1);
      else setActiveIndex(activeIndex <= 0 ? last : activeIndex - 1);
    } else if (event.key === "Enter" && listVisible && activeIndex >= 0) {
      event.preventDefault();
      choose(places[activeIndex]);
    }
  }

  return (
    <div className="place-search">
      <label htmlFor={`${id}-input`}>{label}</label>
      <input
        id={`${id}-input`}
        type="text"
        role="combobox"
        autoComplete="off"
        placeholder="Search for a building"
        maxLength={MAX_QUERY_LENGTH}
        value={text}
        aria-autocomplete="list"
        aria-expanded={listVisible}
        aria-controls={`${id}-list`}
        aria-activedescendant={listVisible && activeIndex >= 0 ? `${id}-option-${activeIndex}` : undefined}
        aria-describedby={`${id}-status`}
        onChange={(event) => handleType(event.target.value)}
        onFocus={() => setOpen(true)}
        onBlur={handleBlur}
        onKeyDown={handleKeyDown}
      />
      <ul id={`${id}-list`} role="listbox" aria-label={`${label} suggestions`} hidden={!listVisible}>
        {places.map((place, index) => (
          <li
            key={place.id}
            id={`${id}-option-${index}`}
            role="option"
            aria-selected={index === activeIndex}
            // Pressing the mouse would blur the input and close the list before the click lands.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(place)}
          >
            {place.name}
          </li>
        ))}
      </ul>
      <div id={`${id}-status`} className="search-status" aria-live="polite">
        {search.status === "loading" && <p>Searching…</p>}
        {search.status === "error" && <p className="error">{search.message}</p>}
        {search.status === "success" && places.length === 0 && <p>No places found. Try another name.</p>}
        {listVisible && (
          <p className="visually-hidden">
            {places.length === 1 ? "1 suggestion" : `${places.length} suggestions`}. Use the arrow keys to choose.
          </p>
        )}
      </div>
    </div>
  );
}
