const STATUS_LABELS: Record<string, string> = {
  needs_review: "Needs Review",
  auto_approved: "Auto-Approved",
  approved: "Approved",
  rejected: "Rejected",
};

const ACTION_LABELS: Record<string, string> = {
  edited: "Saved Draft",
  approved: "Approved",
  rejected: "Rejected",
};

export function formatStatus(status: string): string {
  return STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export function formatReviewAction(action: string): string {
  return ACTION_LABELS[action] ?? action;
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}
