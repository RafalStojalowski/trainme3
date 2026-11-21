// Imiona i nazwiska: każdy człon zaczyna się wielką literą (reszta bez zmian).
export function capitalizeName(name) {
  if (!name) return name;
  return name.replace(/(^|[\s-])(\p{L})/gu, (_, sep, letter) => sep + letter.toUpperCase());
}

// "2026-12-25" -> "25.12.2026" (bez strefy czasowej - data z kalendarza, nie chwila w czasie).
export function formatDate(isoDate) {
  const [year, month, day] = String(isoDate).slice(0, 10).split("-");
  return year && month && day ? `${day}.${month}.${year}` : String(isoDate);
}
