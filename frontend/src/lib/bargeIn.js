// Przerywanie asystenta głosem w rozmowach testowych. Mikrofon słucha też wtedy, gdy asystent mówi,
// więc na głośnikach słyszy samego asystenta - te funkcje odróżniają jego echo od słów rozmówcy.

const CHARS_PER_SECOND = 15; // gdy przeglądarka nie poda długości nagrania

function words(text) {
  return [...text.toLowerCase().matchAll(/\p{L}{2,}/gu)].map((match) => ({
    word: match[0],
    end: match.index + match[0].length,
  }));
}

function sameWord(heard, spoken) {
  if (heard === spoken) return true;
  // Niedokończone albo inaczej odmienione słowo to nadal echo.
  if (heard.length >= 4 && spoken.startsWith(heard)) return true;
  return heard.length >= 5 && spoken.startsWith(heard.slice(0, 5));
}

/** Czy usłyszany tekst to rozmówca, a nie echo wypowiedzi asystenta. */
export function isInterruption(heard, spoken) {
  const heardWords = words(heard);
  const spokenWords = words(spoken);
  const fresh = heardWords.filter(({ word }) => !spokenWords.some((other) => sameWord(word, other.word)));
  // Jedno obce słowo wśród słów asystenta to zwykle błąd rozpoznawania; samo („stop”, „nie”) już nie.
  return fresh.length >= 2 || (fresh.length === 1 && heardWords.length === 1);
}

/** Usuwa z początku tekstu fragment wypowiedzi asystenta (co najmniej dwa kolejne słowa). */
export function withoutEcho(heard, spoken) {
  const heardWords = words(heard);
  const spokenWords = words(spoken);
  let longest = 0;
  for (let start = 0; start < spokenWords.length; start++) {
    let length = 0;
    while (
      length < heardWords.length &&
      start + length < spokenWords.length &&
      sameWord(heardWords[length].word, spokenWords[start + length].word)
    ) {
      length++;
    }
    longest = Math.max(longest, length);
  }
  if (longest < 2) return heard.trim();
  return heard.slice(heardWords[longest - 1].end).replace(/^[\s.,!?;:–-]+/u, "").trim();
}

/** Dzieli wypowiedź na część, którą rozmówca zdążył usłyszeć, i resztę (cięcie na granicy słowa). */
export function splitHeard(text, audio) {
  const seconds = audio?.currentTime ?? 0;
  const duration = Number.isFinite(audio?.duration) && audio.duration > 0 ? audio.duration : text.length / CHARS_PER_SECOND;
  const position = Math.min(text.length, Math.round((text.length * seconds) / duration));
  if (position === text.length) return { heard: text, unheard: "" };
  const cut = Math.max(0, text.lastIndexOf(" ", position));
  return { heard: text.slice(0, cut).trim(), unheard: text.slice(cut).trim() };
}
