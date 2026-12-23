import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";

import { api } from "../api";
import { Button, FIELD } from "../ui";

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

  const field = `mt-1.5 font-normal ${FIELD}`;
  return (
    <main className="grid min-h-dvh place-items-center bg-brand p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-2xl bg-surface p-7 sm:p-9">
        <div>
          <img src="/icon.svg" alt="" className="mb-5 size-12" />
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
          <p role="alert" className="rounded-lg bg-urgent-soft px-3 py-2 font-medium text-urgent">
            {logIn.error.message}
          </p>
        )}
        <div className="grid pt-1">
          <Button main type="submit" busy={logIn.isPending} disabled={logIn.isPending}>
            {logIn.isPending ? "Logging in" : "Log in"}
          </Button>
        </div>
      </form>
    </main>
  );
}
