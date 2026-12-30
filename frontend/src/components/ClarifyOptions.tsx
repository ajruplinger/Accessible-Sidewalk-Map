import { useEffect, useId, useRef } from "react";
import type { ClarifyQuestion, Place } from "../api/types";

/** The same names the search boxes use, so it is clear which end a question is about. */
const END_LABELS = { from: "Start (A)", to: "End (B)" };

interface ClarifyOptionsProps {
  question: ClarifyQuestion;
  /** True for a second question, which should receive keyboard focus. See the effect below. */
  takeFocus: boolean;
  onChoose: (place: Place) => void;
}

/**
 * Ask which place the user meant, with one button per option.
 * Every option waits for a click, even a lone one: the app never picks a place for the user.
 */
export default function ClarifyOptions({ question, takeFocus, onChoose }: ClarifyOptionsProps) {
  const questionId = useId();
  const questionRef = useRef<HTMLParagraphElement>(null);

  // Answering a question removes the button that had keyboard focus, and the browser would then
  // send the next Tab press back to the top of the page. Focusing the new question prevents that.
  useEffect(() => {
    if (takeFocus) questionRef.current?.focus();
  }, [question, takeFocus]);

  return (
    <div className="clarify" role="group" aria-labelledby={questionId}>
      {/* tabIndex -1 lets code focus this text without adding a stop for people pressing Tab. */}
      <p id={questionId} ref={questionRef} tabIndex={-1}>
        <strong>{END_LABELS[question.field]}:</strong> {question.question}
      </p>
      <ul>
        {question.options.map((place) => (
          <li key={place.id}>
            <button type="button" onClick={() => onChoose(place)}>{place.name}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}
