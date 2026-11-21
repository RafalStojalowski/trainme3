// Godziny otwarcia: { mon: [{ open: "09:00", close: "17:00" }], ..., sun: [] } - pusta lista = nieczynne.
export const WEEKDAYS = [
  { key: "mon", label: "Poniedziałek" },
  { key: "tue", label: "Wtorek" },
  { key: "wed", label: "Środa" },
  { key: "thu", label: "Czwartek" },
  { key: "fri", label: "Piątek" },
  { key: "sat", label: "Sobota" },
  { key: "sun", label: "Niedziela" },
];

export const MAX_RANGES_PER_DAY = 3;

// API zwraca czas z sekundami ("09:00:00"), pola <input type="time"> pracują na "HH:MM".
export function normalizeHours(hours) {
  return Object.fromEntries(
    WEEKDAYS.map(({ key }) => [
      key,
      (hours?.[key] ?? []).map((range) => ({ open: range.open.slice(0, 5), close: range.close.slice(0, 5) })),
    ]),
  );
}

export function emptyHours() {
  return Object.fromEntries(WEEKDAYS.map(({ key }) => [key, []]));
}

// Ten sam warunek co w backendzie - komunikat po polsku zamiast ogólnego błędu 422.
export function hoursError(hours) {
  for (const { key, label } of WEEKDAYS) {
    const ranges = [...(hours[key] ?? [])].sort((a, b) => a.open.localeCompare(b.open));
    for (const range of ranges) {
      if (!range.open || !range.close) return `${label}: uzupełnij godziny otwarcia i zamknięcia.`;
      if (range.close <= range.open) return `${label}: godzina zamknięcia musi być późniejsza niż otwarcia.`;
    }
    for (let i = 1; i < ranges.length; i++) {
      if (ranges[i - 1].close > ranges[i].open) return `${label}: przedziały godzin nie mogą się nakładać.`;
    }
  }
  return "";
}

export function hoursSummary(hours) {
  return WEEKDAYS.map(({ key, label }) => {
    const ranges = hours?.[key] ?? [];
    const value = ranges.length ? ranges.map((r) => `${r.open.slice(0, 5)}–${r.close.slice(0, 5)}`).join(", ") : "nieczynne";
    return { key, label, value };
  });
}
