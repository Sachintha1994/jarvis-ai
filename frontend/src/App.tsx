import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, ApiError, type User } from "./api";
import { setTimezone } from "./format";
import { useRoute } from "./route";
import { Assistant } from "./screens/Assistant";
import { Briefing, EarlierBriefing } from "./screens/Briefing";
import { Contacts } from "./screens/Contacts";
import { EmailList } from "./screens/EmailList";
import { EmailView } from "./screens/EmailView";
import { Integrations } from "./screens/Integrations";
import { Login } from "./screens/Login";
import { Overview } from "./screens/Overview";
import { Settings } from "./screens/Settings";
import { Tasks } from "./screens/Tasks";
import { Button, Problem, Skeleton } from "./ui";

export function App() {
  const queries = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: api.me });
  const loggedOut = me.error instanceof ApiError && me.error.status === 401;

  // A session can end while a screen is open. Any 401 then leads back to the login.
  useEffect(
    () =>
      queries.getQueryCache().subscribe(({ query, type }) => {
        const { error } = query.state;
        const ended = type === "updated" && error instanceof ApiError && error.status === 401;
        if (ended && query.queryKey[0] !== "me") void queries.invalidateQueries({ queryKey: ["me"] });
      }),
    [queries],
  );

  if (loggedOut) return <Login />;
  if (me.data) {
    setTimezone(me.data.timezone);
    return <Frame user={me.data} />;
  }
  return (
    <main className="mx-auto max-w-5xl p-6">
      {me.error ? <Problem error={me.error} retry={() => void me.refetch()} /> : <Skeleton rows={4} />}
    </main>
  );
}

const SCREENS = [
  ["", "Overview"],
  ["briefing", "Daily briefing"],
  ["emails", "Email"],
  ["tasks", "Tasks"],
  ["contacts", "Contacts"],
  ["assistant", "Assistant"],
  ["integrations", "Integrations"],
  ["settings", "Settings"],
] as const;

function Frame({ user }: { user: User }) {
  const queries = useQueryClient();
  const { path } = useRoute();
  const [section = "", id] = path;
  // Only on a phone, where the menu is folded away
  const [open, setOpen] = useState(false);

  async function logOut() {
    try {
      await api.logOut();
    } finally {
      // Forgets all mail held in the browser, and finds out that the session is over
      await queries.resetQueries();
    }
  }

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[13rem_1fr]">
      <header className="flex flex-wrap items-center gap-1 bg-brand px-4 py-3 text-brand-ink md:sticky md:top-0 md:h-dvh md:flex-col md:flex-nowrap md:items-stretch md:overflow-y-auto md:px-3 md:py-6">
        <a href="#/" className="mr-3 flex items-center gap-2 px-2 text-lg font-semibold md:mb-6">
          <img src="/icon.svg" alt="" className="size-7 rounded-lg ring-1 ring-white/20" />
          Jarvis
        </a>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="menu"
          onClick={() => setOpen(!open)}
          className="ml-auto rounded-lg px-3 py-2 font-medium ring-1 ring-white/30 md:hidden"
        >
          Menu
        </button>
        <nav
          id="menu"
          aria-label="Main"
          onClick={() => setOpen(false)}
          className={`w-full flex-col gap-1 max-md:order-last md:flex ${open ? "flex" : "hidden"}`}
        >
          {SCREENS.map(([path, name]) => (
            <NavLink key={path} href={`#/${path}`} active={section === path}>
              {name}
            </NavLink>
          ))}
        </nav>
        <div className={`text-sm md:mt-auto md:block md:px-3 md:pt-6 ${open ? "order-last w-full px-3" : "hidden"}`}>
          <p className="mb-2 truncate opacity-75" title={user.email}>
            {user.email}
          </p>
          <button type="button" onClick={() => void logOut()} className="py-2 underline underline-offset-4 md:py-0">
            Log out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl min-w-0 px-4 py-6 sm:px-8 sm:py-8">
        <Screen section={section} id={id} user={user} />
      </main>
    </div>
  );
}

function Screen({ section, id, user }: { section: string; id: string | undefined; user: User }) {
  switch (section) {
    case "":
      return <Overview />;
    case "briefing":
      return id ? <EarlierBriefing key={id} day={id} /> : <Briefing />;
    case "emails":
      return id ? <EmailView key={id} id={id} /> : <EmailList />;
    case "tasks":
      return <Tasks />;
    case "contacts":
      return <Contacts />;
    case "assistant":
      return <Assistant id={id} />;
    case "integrations":
      return <Integrations />;
    case "settings":
      return <Settings user={user} />;
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">This page does not exist</h1>
      <Button onClick={() => (window.location.hash = "#/")}>Go to the overview</Button>
    </div>
  );
}

function NavLink({ href, active, children }: { href: string; active: boolean; children: string }) {
  return (
    <a
      href={href}
      aria-current={active ? "page" : undefined}
      className={`rounded-lg px-3 py-2 font-medium ${active ? "bg-white/15" : "opacity-80 hover:bg-white/10 hover:opacity-100"}`}
    >
      {children}
    </a>
  );
}
