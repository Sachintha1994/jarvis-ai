import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api, ApiError, type User } from "./api";
import { setTimezone } from "./format";
import { Icon, type IconName } from "./icons";
import { useNotifications } from "./notifications";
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
    <main className="mx-auto max-w-6xl p-6">
      {me.error ? <Problem error={me.error} retry={() => void me.refetch()} /> : <Skeleton rows={4} />}
    </main>
  );
}

const SCREENS: { path: string; name: string; icon: IconName; phone?: boolean }[] = [
  { path: "", name: "Overview", icon: "home", phone: true },
  { path: "briefing", name: "Daily briefing", icon: "briefing" },
  { path: "emails", name: "Email", icon: "mail", phone: true },
  { path: "tasks", name: "Tasks", icon: "tasks", phone: true },
  { path: "assistant", name: "Assistant", icon: "assistant", phone: true },
  { path: "contacts", name: "Contacts", icon: "contacts" },
  { path: "integrations", name: "Integrations", icon: "integrations" },
  { path: "settings", name: "Settings", icon: "settings" },
];
// A phone has room for the daily ones at the bottom. The others are behind "More".
const DAILY = SCREENS.filter(({ phone }) => phone);
const OTHERS = SCREENS.filter(({ phone }) => !phone);

function Frame({ user }: { user: User }) {
  const queries = useQueryClient();
  const { path } = useRoute();
  const [section = "", id] = path;
  useNotifications();
  const name = SCREENS.find(({ path }) => path === section)?.name;

  useEffect(() => {
    document.title = name ? `${name} - Jarvis` : "Jarvis";
  }, [name]);

  async function logOut() {
    try {
      await api.logOut();
    } finally {
      // Forgets all mail held in the browser, and finds out that the session is over
      await queries.resetQueries();
    }
  }

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[14rem_1fr]">
      <header className="flex items-center border-white/10 bg-brand px-4 py-2.5 text-brand-ink md:sticky md:border-r md:top-0 md:h-dvh md:flex-col md:items-stretch md:overflow-y-auto md:px-3 md:py-5">
        <a href="#/" className="flex items-center gap-2.5 large text-lg font-semibold focus-visible:outline-lime md:mb-6 md:px-3">
          <img src="/icon.svg" alt="" className="size-8 rounded-lg ring-1 ring-white/25" />
          Jarvis
        </a>
        <nav aria-label="Main" className="hidden flex-col gap-1 md:flex">
          {SCREENS.map(({ path, name, icon }) => (
            <a
              key={path}
              href={`#/${path}`}
              onClick={toTop}
              aria-current={section === path ? "page" : undefined}
              className="flex items-center gap-3 rounded-lg px-3 py-2.5 font-medium text-white/75 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-lime aria-[current]:bg-lime aria-[current]:text-lime-ink"
            >
              <Icon name={icon} />
              {name}
            </a>
          ))}
        </nav>
        <div className="mt-auto hidden border-t border-white/15 px-3 pt-4 text-sm md:block">
          <p className="truncate text-white/80" title={user.email}>
            {user.email}
          </p>
          <button type="button" onClick={() => void logOut()} className="mt-1 flex min-h-9 items-center gap-2 font-medium underline-offset-4 hover:underline focus-visible:outline-lime">
            <Icon name="logout" className="size-4.5" />
            Log out
          </button>
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl min-w-0 px-4 pt-6 pb-28 sm:px-8 md:py-8">
        <Screen section={section} id={id} user={user} />
      </main>
      <PhoneMenu section={section} email={user.email} logOut={() => void logOut()} />
    </div>
  );
}

/** A new screen starts at its top. Back and Forward keep their place. */
function toTop() {
  window.scrollTo(0, 0);
}

/** The screen that is open has its icon on lime */
function TabIcon({ name }: { name: IconName }) {
  return (
    <span className="rounded-full px-4 py-0.5 transition-colors group-aria-expanded:bg-lime group-aria-expanded:text-lime-ink group-aria-[current]:bg-lime group-aria-[current]:text-lime-ink">
      <Icon name={name} className="size-5.5" />
    </span>
  );
}

function PhoneMenu({ section, email, logOut }: { section: string; email: string; logOut: () => void }) {
  const [open, setOpen] = useState(false);
  const more = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      more.current?.focus();
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [open]);
  function go() {
    setOpen(false);
    toTop();
  }
  const tab =
    "flex min-h-14 flex-col items-center justify-center gap-0.5 group text-xs font-medium text-muted focus-visible:-outline-offset-2 aria-[current]:text-ink aria-expanded:text-ink";
  return (
    <div className="md:hidden">
      {open && <div className="fixed inset-0 z-10 bg-black/40" onClick={() => setOpen(false)} />}
      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)]">
        <div className="grid grid-cols-5">
          {DAILY.map(({ path, name, icon }) => (
            <a key={path} href={`#/${path}`} onClick={go} aria-current={section === path ? "page" : undefined} className={tab}>
              <TabIcon name={icon} />
              {name}
            </a>
          ))}
          <button
            ref={more}
            type="button"
            aria-expanded={open}
            aria-controls="more"
            aria-current={OTHERS.some(({ path }) => path === section) ? "true" : undefined}
            onClick={() => setOpen(!open)}
            className={tab}
          >
            <TabIcon name="more" />
            More
          </button>
        </div>
        {/* After the button, so that the keyboard reaches it next */}
        <div id="more" hidden={!open} className="absolute inset-x-0 bottom-full rounded-t-2xl border-t border-line bg-surface p-3">
          {OTHERS.map(({ path, name, icon }) => (
            <a
              key={path}
              href={`#/${path}`}
              onClick={go}
              aria-current={section === path ? "page" : undefined}
              className="flex min-h-12 items-center gap-3 rounded-lg px-3 font-medium aria-[current]:bg-lime aria-[current]:text-lime-ink"
            >
              <Icon name={icon} />
              {name}
            </a>
          ))}
          <div className="mt-2 border-t border-line pt-2">
            <button type="button" onClick={logOut} className="flex min-h-12 w-full items-center gap-3 rounded-lg px-3 text-left font-medium">
              <Icon name="logout" />
              <span className="min-w-0">
                Log out <span className="block truncate text-sm font-normal text-muted">{email}</span>
              </span>
            </button>
          </div>
        </div>
      </nav>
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
      <h1 className="text-2xl font-medium">This page does not exist</h1>
      <Button onClick={() => (window.location.hash = "#/")}>Go to the overview</Button>
    </div>
  );
}
