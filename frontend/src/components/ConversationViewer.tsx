export function ConversationViewer({
  turns,
}: {
  turns: Array<{ turn_index: number; user_message?: string; expected_response?: string; normalized_response?: string | null }>;
}) {
  return (
    <div className="space-y-3">
      {turns.map((turn) => (
        <div key={turn.turn_index} className="space-y-2">
          {turn.user_message ? <div className="ml-8 rounded-2xl bg-soft px-4 py-3 text-sm">{turn.user_message}</div> : null}
          <div className="mr-8 rounded-2xl border border-line bg-white px-4 py-3 text-sm">
            {turn.normalized_response || turn.expected_response || "Waiting for the agent response"}
          </div>
        </div>
      ))}
    </div>
  );
}
