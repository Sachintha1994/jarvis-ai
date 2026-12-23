import { useMutation, useQueryClient } from "@tanstack/react-query";

import { api, type Approval as Data } from "./api";
import { deadline } from "./format";
import { Button } from "./ui";

const ACTIONS: Record<string, { ask: string; done: string }> = {
  CREATE_TASK: { ask: "Add this task?", done: "Task added" },
  COMPLETE_TASK: { ask: "Mark this task as finished?", done: "Task finished" },
  REMEMBER: { ask: "Remember this?", done: "Remembered" },
};

const RESULTS: Partial<Record<Data["status"], string>> = {
  APPROVED: "Doing it now",
  REJECTED: "You said no, so nothing changed",
  EXPIRED: "This was open for more than a day, so nothing changed",
  FAILED: "This did not work, so nothing changed",
};

/** Shows exactly what will happen. The server runs the stored version of it, once. */
export function Approval({ approval }: { approval: Data }) {
  const queries = useQueryClient();
  const decide = useMutation({
    mutationFn: (decision: "APPROVED" | "REJECTED") => api.decide(approval.id, decision),
    onSettled: async () => {
      await queries.invalidateQueries({ queryKey: ["approvals"] });
      await queries.invalidateQueries({ queryKey: ["messages"] });
      // The worker needs a moment to carry it out
      setTimeout(() => void queries.invalidateQueries({ queryKey: ["tasks"] }), 2500);
    },
  });
  const { title, content, due_at } = approval.payload;
  const words = ACTIONS[approval.action_type];
  const pending = approval.status === "PENDING";
  return (
    <div className={`rounded-xl px-5 py-4 ${pending ? "bg-important-soft" : "border border-line"}`}>
      <p className="font-semibold">
        {pending ? (words?.ask ?? "Allow this?") : approval.status === "EXECUTED" ? (words?.done ?? "Done") : RESULTS[approval.status]}
      </p>
      <p className="break-words">
        {title ?? content ?? JSON.stringify(approval.payload)}
        {due_at && <span className="text-muted">, due {deadline(due_at)}</span>}
      </p>
      {pending && (
        <div className="mt-3 flex gap-3">
          <Button main onClick={() => decide.mutate("APPROVED")} disabled={decide.isPending}>
            Yes
          </Button>
          <Button onClick={() => decide.mutate("REJECTED")} disabled={decide.isPending}>
            No
          </Button>
        </div>
      )}
      {decide.error && (
        <p role="alert" className="mt-2 text-urgent">
          {decide.error.message}
        </p>
      )}
    </div>
  );
}
