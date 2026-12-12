// Pytanie po początku rozmowy. To samo robi backend (follow_up_for w app/core/voice/prompt.py).
const FOLLOW_UP = "W czym mogę pomóc?";

/** Pytanie, które asystent sam doda po tekście właściciela. Puste, gdy tekst kończy się pytaniem. */
export function followUpFor(text) {
  return /\?["”»\s]*$/.test(text) ? "" : FOLLOW_UP;
}
