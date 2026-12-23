import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, type EmailDetail } from "../api";
import { deadline, fullDate } from "../format";
import { Icon } from "../icons";
import { Avatar, Button, Panel, PriorityLabel, Problem, Skeleton, Tag } from "../ui";

export function EmailView({ id }: { id: string }) {
  const email = useQuery({ queryKey: ["email", id], queryFn: () => api.email(id) });
  const { data } = email;
  // The list this was opened from can be scrolled far down
  useEffect(() => {
    // Braces matter: newer Chrome returns a Promise here, which React would call as a cleanup
    window.scrollTo(0, 0);
  }, []);
  return (
    <div className="space-y-6">
      <Button icon="back" onClick={() => (window.history.length > 1 ? window.history.back() : (window.location.hash = "#/emails"))}>
        Back
      </Button>
      {email.error && <Problem error={email.error} retry={() => void email.refetch()} />}
      {email.isPending && <Skeleton rows={4} />}
      {data && (
        <>
          <div>
            <h1 className="max-w-4xl text-2xl font-semibold text-balance break-words sm:text-3xl">{data.subject || "(no subject)"}</h1>
            <div className="mt-4 flex items-start gap-3.5">
              <Avatar name={data.sender.name || data.sender.address} />
              <div className="min-w-0">
                <p className="wrap-anywhere">
                  <span className="font-semibold">{data.sender.name || data.sender.address}</span>{" "}
                  {data.sender.name && <span className="text-muted">{data.sender.address}</span>}
                </p>
                <p className="text-muted wrap-anywhere">
                  <time dateTime={data.received_at}>{fullDate(data.received_at)}</time>, in {data.mailbox}
                </p>
              </div>
            </div>
          </div>
          {/* The summary comes first on a phone, and beside the message where there is room */}
          <div className="grid items-start gap-6 lg:grid-cols-[1.7fr_1fr]">
            <div className="min-w-0 lg:sticky lg:top-8 lg:order-last">
              <Analysis email={data} />
            </div>
            <Panel title="Original message">
              {/* Always plain text: mail from strangers is never shown as HTML */}
              <p className="max-w-[75ch] px-5 pt-1 pb-6 leading-relaxed break-words whitespace-pre-wrap">
                {data.body_text?.trim() || "This message has no text."}
              </p>
            </Panel>
          </div>
        </>
      )}
    </div>
  );
}

function Analysis({ email: { analysis, processing_status } }: { email: EmailDetail }) {
  if (!analysis) {
    return (
      <p className="rounded-2xl bg-accent-soft px-5 py-4">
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
        <p className="leading-relaxed break-words">{analysis.summary}</p>
        {(analysis.requires_reply || analysis.deadline) && (
          <p className="flex flex-wrap gap-2">
            {analysis.requires_reply &&
              (analysis.replied ? (
                <Tag icon="check">You have answered</Tag>
              ) : (
                <Tag tone="good" icon="reply">
                  Needs a reply
                </Tag>
              ))}
            {analysis.deadline && <Tag icon="clock">Due {deadline(analysis.deadline)}</Tag>}
          </p>
        )}
        {analysis.deadline_text && <p className="text-sm text-muted">The date comes from the words “{analysis.deadline_text}”.</p>}
        {analysis.action_items.length > 0 && (
          <div>
            <h3 className="font-semibold">What you need to do</h3>
            <ul className="mt-2 space-y-2">
              {analysis.action_items.map((item) => (
                <li key={item} className="flex gap-2.5">
                  <Icon name="next" className="mt-0.5 size-4.5 text-accent" />
                  <span className="min-w-0 break-words">{item}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="border-t border-line pt-3 text-sm text-muted">The AI can be wrong. Check the original before you act on it.</p>
      </div>
    </Panel>
  );
}
