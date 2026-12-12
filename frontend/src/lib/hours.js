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

// Godziny pracy jednej osoby w kilku miejscach: entries = [{ name, hours }]. Ten sam warunek co w backendzie.
export function hoursConflict(entries) {
  for (const { key, label } of WEEKDAYS) {
    const ranges = entries
      .flatMap(({ name, hours }) => (hours[key] ?? []).map((range) => ({ ...range, name })))
      .sort((a, b) => a.open.localeCompare(b.open) || a.close.localeCompare(b.close));
    for (let i = 1; i < ranges.length; i++) {
      if (ranges[i - 1].close > ranges[i].open) {
        return `${label}: godziny pracy nakładają się w lokalizacjach „${ranges[i - 1].name}” i „${ranges[i].name}”.`;
      }
    }
  }
  return "";
}

// Krótki zapis w jednej linii, np. "pon 8:00–12:00, śr 14:00–18:00".
const SHORT_DAYS = { mon: "pon", tue: "wt", wed: "śr", thu: "czw", fri: "pt", sat: "sob", sun: "niedz" };

export function hoursLine(hours) {
  const days = WEEKDAYS.filter(({ key }) => hours?.[key]?.length).map(
    ({ key }) => `${SHORT_DAYS[key]} ${hours[key].map((r) => `${r.open.slice(0, 5)}–${r.close.slice(0, 5)}`).join(" i ")}`,
  );
  return days.join(", ") || "brak godzin";
}

export function hoursSummary(hours) {
  return WEEKDAYS.map(({ key, label }) => {
    const ranges = hours?.[key] ?? [];
    const value = ranges.length ? ranges.map((r) => `${r.open.slice(0, 5)}–${r.close.slice(0, 5)}`).join(", ") : "nieczynne";
    return { key, label, value };
  });
}
