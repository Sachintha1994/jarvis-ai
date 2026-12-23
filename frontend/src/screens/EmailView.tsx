import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, type EmailDetail } from "../api";
import { deadline, fullDate } from "../format";
import { Button, Panel, PriorityLabel, Problem, Skeleton } from "../ui";

export function EmailView({ id }: { id: string }) {
  const email = useQuery({ queryKey: ["email", id], queryFn: () => api.email(id) });
  const { data } = email;
  // The list this was opened from can be scrolled far down
  useEffect(() => {
    // Braces matter: newer Chrome returns a Promise here, which React would call as a cleanup
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="max-w-3xl space-y-6">
      <Button onClick={() => (window.history.length > 1 ? window.history.back() : (window.location.hash = "#/emails"))}>
        Back
      </Button>
      {email.error && <Problem error={email.error} retry={() => void email.refetch()} />}
      {email.isPending && <Skeleton rows={4} />}
      {data && (
        <>
          <div>
            <h1 className="text-2xl font-semibold text-balance break-words">{data.subject || "(no subject)"}</h1>
            <p className="mt-2 break-words">
              <span className="font-medium">{data.sender.name || data.sender.address}</span>{" "}
              {data.sender.name && <span className="text-muted">{data.sender.address}</span>}
            </p>
            <time dateTime={data.received_at} className="text-muted">
              {fullDate(data.received_at)}
            </time>
            <p className="text-muted wrap-anywhere">In {data.mailbox}</p>
          </div>
          <Analysis email={data} />
          <Panel title="Original message">
            {/* Always plain text: mail from strangers is never shown as HTML */}
            <p className="px-5 pb-5 leading-relaxed break-words whitespace-pre-wrap">
              {data.body_text?.trim() || "This message has no text."}
            </p>
          </Panel>
        </>
      )}
    </div>
  );
}

function Analysis({ email: { analysis, processing_status } }: { email: EmailDetail }) {
  if (!analysis) {
    return (
      <p className="rounded-xl border border-line bg-notice px-5 py-4">
        {processing_status === "PENDING"
          ? "The AI has not read this email yet. The summary appears here when it has."
          : processing_status === "FAILED"
            ? "The AI could not read this email, so there is no summary."
            : "The AI model was off when this email arrived, so there is no summary."}
      </p>
    );
  }
  return (
    <Panel title="Summary by the AI" link={<PriorityLabel priority={analysis.priority} />}>
      <div className="space-y-4 px-5 pb-5">
        <p className="text-lg leading-relaxed">{analysis.summary}</p>
        {analysis.action_items.length > 0 && (
          <div>
            <h3 className="font-semibold">What you need to do</h3>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {analysis.action_items.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        )}
        {analysis.deadline && (
          <p>
            <span className="font-semibold">Due {deadline(analysis.deadline)}</span>
            {analysis.deadline_text && <span className="text-muted">, from the words “{analysis.deadline_text}”</span>}
          </p>
        )}
        {analysis.requires_reply && <p>{analysis.replied ? "You have answered this." : "This needs a reply from you."}</p>}
        <p className="text-sm text-muted">The AI can be wrong. Check the original before you act on it.</p>
      </div>
    </Panel>
  );
}
