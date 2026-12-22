/** Words for the API's codes in the admin console. */
export const DIRECTION: Record<string, string> = { WEB: "Browser test", OUTBOUND: "Outbound", INBOUND: "Inbound" };

export const ROLE_LABEL: Record<string, string> = {
  OWNER: "Owner",
  ADMIN: "Admin",
  BUILDER: "Builder",
  CAMPAIGN_MANAGER: "Campaign manager",
  DEVELOPER: "Developer",
  VIEWER: "Viewer",
};

export const CAMPAIGN_STATUS: Record<string, { label: string; tone: "live" | "success" | "warning" | "danger" | "neutral" }> = {
  DRAFT: { label: "Draft", tone: "neutral" },
  RUNNING: { label: "Running", tone: "live" },
  PAUSED: { label: "Paused", tone: "warning" },
  COMPLETED: { label: "Completed", tone: "success" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
};

/** "admin_hangup" -> "Ended by a platform admin", unknown codes -> "Some code". */
export const END_REASON: Record<string, string> = {
  admin_hangup: "Ended by a platform admin",
  cancelled: "Hung up from the console",
  agent_did_not_join: "Agent never joined",
  dispatch_failed: "Could not start the agent",
  busy: "Busy",
  no_answer: "No answer",
  voicemail: "Answering machine",
  dial_failed: "Could not dial",
  user_hangup: "Caller hung up",
  participant_disconnected: "Caller hung up",
  completed: "Completed",
  technical_error: "Technical problem, agent apologised",
  runtime_error: "Voice runtime failed",
  no_response: "Nobody spoke",
  caller_silent: "Caller went quiet",
  error: "Error",
};
