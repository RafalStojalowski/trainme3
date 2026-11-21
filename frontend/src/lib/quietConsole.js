// W wersji produkcyjnej nic z aplikacji nie trafia do konsoli przeglądarki - komunikaty błędów,
// stosy wywołań i logi bibliotek zdradzają budowę aplikacji i dane z odpowiedzi API.
// Błędy pokazujemy użytkownikowi w interfejsie; lokalnie (npm run dev) konsola działa normalnie.
export function quietConsole() {
  if (!import.meta.env.PROD) return;

  const noop = () => {};
  for (const method of ["log", "info", "debug", "warn", "error", "trace", "dir", "table", "group", "groupCollapsed", "groupEnd", "assert"]) {
    console[method] = noop;
  }

  // Nieobsłużone wyjątki i odrzucone obietnice przeglądarka wypisuje sama - preventDefault to wyłącza.
  window.addEventListener("error", (event) => event.preventDefault());
  window.addEventListener("unhandledrejection", (event) => event.preventDefault());
}
