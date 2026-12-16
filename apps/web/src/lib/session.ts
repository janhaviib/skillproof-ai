import { useSyncExternalStore } from "react";

// The signed-in GitHub login lives in localStorage: no accounts, nothing to remember.
const KEY = "sp-login";
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

export function getLogin(): string | null {
  return localStorage.getItem(KEY);
}

export function setLogin(login: string | null) {
  if (login) localStorage.setItem(KEY, login.toLowerCase());
  else localStorage.removeItem(KEY);
  listeners.forEach((l) => l());
}

export function useLogin(): string | null {
  return useSyncExternalStore(subscribe, getLogin, () => null);
}

export function toggleTheme(): boolean {
  const dark = !document.documentElement.classList.contains("dark");
  document.documentElement.classList.toggle("dark", dark);
  localStorage.setItem("sp-theme", dark ? "dark" : "light");
  return dark;
}
