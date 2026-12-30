import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import { askForRoute } from "../api/client";
import type { AskResponse, ClarifyQuestion, Place, Profile } from "../api/types";
import ClarifyOptions from "./ClarifyOptions";
import { errorMessage } from "./errorMessage";
import { type Endpoints, endpointFromPlace } from "./mapData";

// The API answers 400 to longer questions.
const MAX_QUESTION_LENGTH = 500;

/** What is known about the trip so far, and the questions still to be answered. */
interface Draft {
  from: Place | null;
  to: Place | null;
  profile: Profile;
  questions: ClarifyQuestion[];
}

type AskState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "clarify"; draft: Draft; isFollowUp: boolean }
  | { status: "canceled" }
  | { status: "error"; message: string };

interface AskBoxProps {
  /** The trip now shown on the page. If it changes, an unfinished question is out of date. */
  endpoints: Endpoints;
  profile: Profile;
  onTrip: (endpoints: Endpoints, profile: Profile) => void;
}

/**
 * Plan a trip by typing a sentence.
 *
 * The API turns the sentence into places, asking back when a name matches several. Once both ends
 * are known they go to App through onTrip, and the route loads exactly as if the user had filled in
 * the search boxes. Answering a question therefore never needs a second /api/ask request.
 */
export default function AskBox({ endpoints, profile, onTrip }: AskBoxProps) {
  const id = useId();
  const [text, setText] = useState("");
  const [state, setState] = useState<AskState>({ status: "idle" });
  const submitRef = useRef<HTMLButtonElement>(null);
  // Counts requests, so an answer can tell whether it is still the one being waited for.
  const latestRequest = useRef(0);

  // The user can edit the trip by hand while an answer is on its way or a question is open. The
  // newer choice wins: otherwise a late answer could, say, switch Wheelchair back to Walking.
  useEffect(() => {
    latestRequest.current += 1;
    setState((current) =>
      current.status === "loading" || current.status === "clarify" ? { status: "canceled" } : current,
    );
  }, [endpoints, profile]);

  /** Ask the next open question, or hand over the trip when none are left. */
  function proceed(draft: Draft, isFollowUp: boolean) {
    if (draft.questions.length > 0) {
      setState({ status: "clarify", draft, isFollowUp });
    } else if (draft.from && draft.to) {
      setState({ status: "idle" });
      onTrip({ start: endpointFromPlace(draft.from), end: endpointFromPlace(draft.to) }, draft.profile);
    } else {
      // The API promises a question for every missing end, so this needs a server bug to happen.
      setState({ status: "error", message: "Something went wrong. Please ask again." });
    }
  }

  function handleAnswer(answer: AskResponse) {
    switch (answer.type) {
      case "route":
        proceed({ from: answer.from, to: answer.to, profile: answer.profile, questions: [] }, false);
        break;
      case "clarify":
        proceed(answer, false);
        break;
      case "error":
        setState({ status: "error", message: answer.message });
        break;
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault(); // Otherwise the browser reloads the page to send the form.
    if (state.status === "loading") return;
    const question = text.trim();
    if (question === "") {
      setState({ status: "error", message: "Type where you want to go first." });
      return;
    }
    latestRequest.current += 1;
    const thisRequest = latestRequest.current;
    setState({ status: "loading" });
    askForRoute(question)
      .then((answer) => {
        if (thisRequest === latestRequest.current) handleAnswer(answer);
      })
      .catch((error: unknown) => {
        if (thisRequest === latestRequest.current) setState({ status: "error", message: errorMessage(error) });
      });
  }

  function handleChoose(draft: Draft, place: Place) {
    const [answered, ...remaining] = draft.questions;
    // [answered.field] is a computed key: it sets either "from" or "to".
    proceed({ ...draft, [answered.field]: place, questions: remaining }, true);
    // The clicked button is about to disappear, so move keyboard focus somewhere that stays.
    if (remaining.length === 0) submitRef.current?.focus();
  }

  const loading = state.status === "loading";
  return (
    <section className="ask-box" aria-label="Ask for a route">
      <form onSubmit={handleSubmit}>
        <label htmlFor={`${id}-input`}>Ask for a route</label>
        <div className="ask-row">
          <input
            id={`${id}-input`}
            type="text"
            autoComplete="off"
            maxLength={MAX_QUESTION_LENGTH}
            value={text}
            aria-describedby={`${id}-hint`}
            onChange={(event) => setText(event.target.value)}
          />
          {/* aria-disabled, not disabled: a disabled button would drop keyboard focus. */}
          <button type="submit" ref={submitRef} aria-disabled={loading}>Ask</button>
        </div>
        <p id={`${id}-hint`} className="ask-hint">
          Example: wheelchair route from College Library to the Capitol
        </p>
      </form>
      <div aria-live="polite" aria-busy={loading}>
        {loading && <p>Working out your trip…</p>}
        {state.status === "error" && <p className="error">{state.message}</p>}
        {state.status === "canceled" && <p>Question canceled because you changed the trip.</p>}
        {state.status === "clarify" && (
          <ClarifyOptions
            question={state.draft.questions[0]}
            takeFocus={state.isFollowUp}
            onChoose={(place) => handleChoose(state.draft, place)}
          />
        )}
      </div>
    </section>
  );
}
