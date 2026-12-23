import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api } from "../api";

export function Login() {
  const queries = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const logIn = useMutation({
    mutationFn: () => api.logIn(email.trim(), password),
    onSuccess: () => queries.resetQueries(),
  });

  function submit(event: SubmitEvent) {
    event.preventDefault();
    logIn.mutate();
  }

  const field = "mt-1 w-full rounded-lg border border-line bg-plane px-3 py-2.5";
  return (
    <main className="grid min-h-dvh place-items-center bg-brand p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-2xl bg-surface p-7">
        <div>
          <img src="/icon.svg" alt="" className="mb-4 size-10" />
          <h1 className="text-2xl font-semibold">Log in to Jarvis</h1>
          <p className="mt-1 text-muted">Use your Jarvis password, not the one of your mail.</p>
        </div>
        <label className="block font-medium">
          Email
          <input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} className={field} />
        </label>
        <label className="block font-medium">
          Password
          <input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} className={field} />
        </label>
        {logIn.error && (
          <p role="alert" className="font-medium text-urgent">
            {logIn.error.message}
          </p>
        )}
        <button type="submit" disabled={logIn.isPending} className="w-full rounded-lg bg-brand px-4 py-2.5 font-semibold text-brand-ink ring-1 ring-white/20 disabled:opacity-60">
          {logIn.isPending ? "Logging in" : "Log in"}
        </button>
      </form>
    </main>
  );
}
