// Ostrzeżenie o niezapisanych zmianach. Strona z formularzem rejestruje funkcję, która mówi, czy są takie zmiany,
// a App.svelte pyta o zgodę przed każdą zmianą widoku i przed wylogowaniem.
let hasUnsavedChanges = null;

// Zwraca funkcję wyrejestrowującą - do użycia jako sprzątanie w $effect.
export function guardUnsavedChanges(check) {
  hasUnsavedChanges = check;
  return () => {
    if (hasUnsavedChanges === check) hasUnsavedChanges = null;
  };
}

export function canLeave() {
  return !hasUnsavedChanges?.() || confirm("Masz niezapisane zmiany. Wyjść bez zapisywania?");
}
