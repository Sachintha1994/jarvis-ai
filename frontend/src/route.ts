import { useSyncExternalStore } from "react";

// The address after "#" says which screen is open, so Back, Forward and reload work.
function subscribe(changed: () => void) {
  window.addEventListener("hashchange", changed);
  return () => window.removeEventListener("hashchange", changed);
}

export interface Route {
  path: string[];
  query: URLSearchParams;
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?", 2);
  return { path: path.split("/").filter(Boolean), query: new URLSearchParams(query) };
}

function link(path: string, params: Record<string, string>): string {
  const query = new URLSearchParams(Object.entries(params).filter(([, value]) => value));
  return query.size ? `${path}?${query}` : path;
}

export const emailsLink = (params: Record<string, string> = {}) => link("#/emails", params);
export const overviewLink = (mailbox: string) => link("#/", { mailbox });
