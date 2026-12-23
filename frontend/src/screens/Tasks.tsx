import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SubmitEvent } from "react";

import { api, type Task, type TaskChanges, type TaskPriority } from "../api";
import { deadline, fieldValues, plural, shortDate } from "../format";
import { useRoute } from "../route";
import { Button, ConfirmButton, EmptyCard, FIELD, Heading, IconButton, LINK, Problem, Skeleton, Tabs, Tag } from "../ui";

export function useTaskChange() {
  const queries = useQueryClient();
  return useMutation({
    mutationFn: ({ id, changes }: { id: string; changes: TaskChanges | null }) =>
      changes === null ? api.deleteTask(id) : api.changeTask(id, changes).then(() => undefined),
    onSettled: () => queries.invalidateQueries({ queryKey: ["tasks"] }),
  });
}

export function Tasks() {
  const done = useRoute().query.get("show") === "done";
  const [adding, setAdding] = useState(false);
  const view = done ? "done" : "open";
  const tasks = useQuery({ queryKey: ["tasks", view], queryFn: () => api.tasks(view), refetchInterval: 60_000 });
  const items = tasks.data?.items ?? [];
  const midnight = `${fieldValues(new Date().toISOString()).date}`;
  const day = (task: Task) => fieldValues(task.due_at).date;
  const groups: [string, Task[]][] = done
    ? [["Finished", items]]
    : [
        ["Overdue", items.filter((task) => task.due_at !== null && new Date(task.due_at) < new Date())],
        ["Today", items.filter((task) => day(task) === midnight && new Date(task.due_at ?? 0) >= new Date())],
        ["Coming", items.filter((task) => day(task) > midnight)],
        ["No date", items.filter((task) => !task.due_at)],
      ];

  return (
    <div className="space-y-5">
      <Heading title="Tasks">
        {!adding && (
          <Button main icon="plus" onClick={() => setAdding(true)}>
            New task
          </Button>
        )}
      </Heading>
      {adding && <TaskForm close={() => setAdding(false)} />}
      <Tabs
        label="Filter"
        items={[
          { text: "To do", href: "#/tasks", active: !done },
          { text: "Finished", href: "#/tasks?show=done", active: done },
        ]}
      />
      {tasks.error && <Problem error={tasks.error} retry={() => void tasks.refetch()} />}
      {tasks.isPending && <Skeleton rows={4} />}
      {tasks.data && items.length === 0 && (
        <EmptyCard icon="tasks">
          {done ? "Nothing is finished yet." : "Nothing to do. Tasks that the AI finds in your mail appear here by themselves."}
        </EmptyCard>
      )}
      {groups.map(
        ([title, rows]) =>
          rows.length > 0 && (
            <section key={title}>
              <div className="mb-2 flex items-baseline justify-between gap-4">
                <h2 className={`font-medium ${title === "Overdue" ? "text-urgent" : "text-muted"}`}>{title}</h2>
                <span className="text-sm text-muted">{plural(rows.length, "task")}</span>
              </div>
              <ul className="overflow-hidden rounded-2xl border border-line bg-surface">
                {rows.map((task) => (
                  <TaskRow key={task.id} task={task} overdue={title === "Overdue"} />
                ))}
              </ul>
            </section>
          ),
      )}
    </div>
  );
}

const PRIORITY: Record<TaskPriority, string> = { HIGH: "High", MEDIUM: "Medium", LOW: "Low" };
const SOURCE: Record<Task["source"], string> = { MANUAL: "", EMAIL: "From an email", ASSISTANT: "Added by Jarvis" };

export function TaskRow({ task, overdue = false }: { task: Task; overdue?: boolean }) {
  const change = useTaskChange();
  const [editing, setEditing] = useState(false);
  const closed = task.status === "COMPLETED" || task.status === "CANCELLED";
  if (editing) {
    return (
      <li className="border-t border-line p-5 first:border-t-0">
        <TaskForm task={task} close={() => setEditing(false)} />
      </li>
    );
  }
  return (
    <li className="flex flex-wrap gap-x-3 border-t border-line py-2 pr-2 pl-4 first:border-t-0 sm:pl-5">
      <input
        type="checkbox"
        checked={closed}
        disabled={change.isPending}
        onChange={() => change.mutate({ id: task.id, changes: { status: closed ? "PENDING" : "COMPLETED" } })}
        aria-label={closed ? `Reopen: ${task.title}` : `Finish: ${task.title}`}
        className="mt-2.5 size-5 shrink-0 accent-accent"
      />
      <div className="min-w-0 flex-1 basis-40 py-2">
        <p className={`break-words ${closed ? "text-muted line-through" : "font-medium"}`}>{task.title}</p>
        {task.notes && <p className="break-words whitespace-pre-wrap text-muted">{task.notes}</p>}
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
          {task.due_at && (
            <span className={overdue ? "font-medium text-urgent" : ""}>
              {overdue ? "Was due" : "Due"} {deadline(task.due_at)}
            </span>
          )}
          {!closed && task.priority === "HIGH" && (
            <Tag tone="important" icon="flag">
              High priority
            </Tag>
          )}
          {!closed && task.priority === "LOW" && <span>Low priority</span>}
          {task.remind_at && <span>Reminder {deadline(task.remind_at)}</span>}
          {task.completed_at && <span>Finished {shortDate(task.completed_at)}</span>}
          {task.source_email_id ? (
            <a href={`#/emails/${task.source_email_id}`} className={LINK}>
              {SOURCE.EMAIL}
            </a>
          ) : (
            SOURCE[task.source] && <span>{SOURCE[task.source]}</span>
          )}
        </p>
        {change.error && (
          <p role="alert" className="text-sm text-urgent">
            {change.error.message}
          </p>
        )}
      </div>
      <div className="ml-auto flex shrink-0 items-start">
        {!closed && <IconButton icon="edit" label={`Edit: ${task.title}`} onClick={() => setEditing(true)} />}
        <ConfirmButton icon="trash" question="Delete it?" onConfirm={() => change.mutate({ id: task.id, changes: null })}>
          {`Delete: ${task.title}`}
        </ConfirmButton>
      </div>
    </li>
  );
}

function TaskForm({ task, close }: { task?: Task; close: () => void }) {
  const queries = useQueryClient();
  const due = fieldValues(task?.due_at ?? null);
  const remind = fieldValues(task?.remind_at ?? null);
  const save = useMutation({
    mutationFn: (values: TaskChanges) => (task ? api.changeTask(task.id, values) : api.addTask(values)),
    onSuccess: async () => {
      await queries.invalidateQueries({ queryKey: ["tasks"] });
      close();
    },
  });

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    save.mutate({
      title: text("title"),
      notes: text("notes") || null,
      priority: text("priority") as TaskPriority,
      // A date without a time means the end of that day
      due_at: text("due") ? `${text("due")}T${text("due_time") || "23:59"}` : null,
      remind_at: text("remind") || null,
    });
  }

  return (
    <form onSubmit={submit} className={`space-y-4 ${task ? "" : "rounded-2xl border border-line bg-surface p-5"}`}>
      <label className="block">
        <span className="font-medium">What needs doing?</span>
        <input name="title" required maxLength={300} defaultValue={task?.title} autoFocus className={`mt-1 ${FIELD}`} />
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        <fieldset className="flex min-w-0 flex-wrap gap-2">
          <label className="min-w-0 flex-1 basis-32">
            <span className="font-medium">Due date</span>
            <input name="due" type="date" defaultValue={due.date} className={`mt-1 ${FIELD}`} />
          </label>
          <label className="min-w-0 flex-1 basis-32">
            <span className="font-medium">Time</span>
            <input name="due_time" type="time" defaultValue={due.time === "23:59" ? "" : due.time} className={`mt-1 ${FIELD}`} />
          </label>
        </fieldset>
        <label>
          <span className="font-medium">Remind me in Jarvis</span>
          <input
            name="remind"
            type="datetime-local"
            defaultValue={remind.date && `${remind.date}T${remind.time}`}
            className={`mt-1 ${FIELD}`}
          />
        </label>
        <label>
          <span className="font-medium">Priority</span>
          <select name="priority" defaultValue={task?.priority ?? "MEDIUM"} className={`mt-1 ${FIELD}`}>
            {Object.entries(PRIORITY).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="font-medium">Notes</span>
          <textarea name="notes" rows={1} maxLength={4000} defaultValue={task?.notes ?? ""} className={`mt-1 ${FIELD}`} />
        </label>
      </div>
      {save.error && (
        <p role="alert" className="text-urgent">
          {save.error.message}
        </p>
      )}
      <div className="flex gap-3">
        <Button main type="submit" disabled={save.isPending}>
          {task ? "Save" : "Add task"}
        </Button>
        <Button onClick={close}>Cancel</Button>
      </div>
    </form>
  );
}
