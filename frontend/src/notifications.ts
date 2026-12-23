import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, ApiError, type Alert } from "./api";
import { deadline, plural } from "./format";

/**
 * Popups of the operating system, for urgent email and close deadlines. Jarvis has to be open in a tab. Reaching a closed
 * browser would need the push service of Google, Microsoft or Mozilla.
 */
const KEY = "jarvis-notifications";
const EVERY = 60_000;
/** More than this at once become one */
const SEPARATE = 3;

export type NotificationState = "on" | "off" | "blocked" | "unsupported";

export function notificationState(): NotificationState {
  if (!("Notification" in window)) return "unsupported";
  if (Notification.permission === "denied") return "blocked";
  return Notification.permission === "granted" && localStorage.getItem(KEY) === "on" ? "on" : "off";
}

export async function turnOn(): Promise<NotificationState> {
  if ((await Notification.requestPermission()) === "granted") {
    localStorage.setItem(KEY, "on");
    showTest();
  }
  return notificationState();
}

export function turnOff(): NotificationState {
  localStorage.removeItem(KEY);
  return notificationState();
}

export function showTest() {
  show("Notifications are on", "Urgent email and close deadlines appear like this.", "#/settings", "test");
}

function show(title: string, body: string, address: string, tag: string) {
  try {
    const popup = new Notification(title, { body, tag });
    popup.onclick = () => {
      window.focus();
      window.location.hash = address;
      popup.close();
    };
  } catch {
    // Chrome on a phone has the function but refuses it
  }
}

function showAlerts(alerts: Alert[]) {
  if (alerts.length > SEPARATE) {
    const urgent = alerts.filter(({ kind }) => kind === "URGENT").length;
    const due = alerts.length - urgent;
    const parts = [urgent && plural(urgent, "urgent email"), due && plural(due, "close deadline")].filter(Boolean);
    show("Jarvis", parts.join(" and "), "#/", "several");
    return;
  }
  for (const { id, kind, title, sender, due_at, email_id } of alerts) {
    const heading = kind === "URGENT" ? `Urgent: ${sender}` : `Due ${due_at ? deadline(due_at) : "soon"}`;
    show(heading, title || "(no subject)", email_id ? `#/emails/${email_id}` : "#/tasks", id);
  }
}

/** Asks once a minute while Jarvis is open. The server gives out each alert once, so several tabs do not repeat it. */
export function useNotifications() {
  const queries = useQueryClient();
  useEffect(() => {
    async function look() {
      if (notificationState() !== "on") return;
      try {
        const { items } = await api.takeAlerts();
        if (!items.length) return;
        showAlerts(items);
        void queries.invalidateQueries({ queryKey: ["overview"] });
        void queries.invalidateQueries({ queryKey: ["emails"] });
      } catch (error) {
        // The session is over. Anything else is tried again in a minute.
        if (error instanceof ApiError && error.status === 401) void queries.invalidateQueries({ queryKey: ["me"] });
      }
    }
    void look();
    const timer = setInterval(() => void look(), EVERY);
    return () => clearInterval(timer);
  }, [queries]);
}
