/**
 * Every TanStack Query cache key in one place. Hooks read with these; mutations invalidate with them, so a save
 * always refreshes the screens that show what changed.
 *
 * Keys are hierarchical: invalidating a prefix refreshes everything under it, e.g. `qk.calls.all(orgId)` refreshes
 * the call list, the dashboard's recent calls, one agent's calls and every open call.
 */
/** Filters of a list, as sent to the API. Part of the key, so each filter combination is cached on its own. */
type Params = Record<string, unknown>;

export const qk = {
  me: ["me"] as const,
  /** Organizations the signed-in user can open (all of them for platform admins). */
  orgs: ["orgs"] as const,

  org: {
    detail: (orgId: string) => ["org", orgId] as const,
    members: (orgId: string) => ["members", orgId] as const,
    audit: (orgId: string) => ["audit", orgId] as const,
    usage: (orgId: string, days: number) => ["usage", orgId, days] as const,
  },

  agents: {
    list: (orgId: string) => ["agents", orgId] as const,
    detail: (orgId: string, agentId: string) => ["agent", orgId, agentId] as const,
    versions: (orgId: string, agentId: string) => ["agent-versions", orgId, agentId] as const,
    templates: ["agent-templates"] as const,
  },

  calls: {
    all: (orgId: string) => ["calls", orgId] as const,
    list: (orgId: string, agent?: string) => ["calls", orgId, "list", agent] as const,
    recent: (orgId: string, agent?: string) => ["calls", orgId, "recent", agent] as const,
    liveCount: (orgId: string) => ["calls", orgId, "live-count"] as const,
    byAgent: (orgId: string, agentId: string) => ["calls", orgId, { agentId }] as const,
    detail: (orgId: string, callId: string) => ["calls", orgId, callId] as const,
    analytics: (orgId: string, days: number, agent?: string) => ["analytics", orgId, days, agent] as const,
  },

  campaigns: {
    list: (orgId: string) => ["campaigns", orgId] as const,
    detail: (orgId: string, campaignId: string) => ["campaign", orgId, campaignId] as const,
    contacts: (orgId: string, campaignId: string) => ["contacts", orgId, campaignId] as const,
    contactsFiltered: (orgId: string, campaignId: string, filter: string) => ["contacts", orgId, campaignId, filter] as const,
    dnd: (orgId: string) => ["dnd", orgId] as const,
  },

  knowledge: { list: (orgId: string) => ["kbs", orgId] as const },
  numbers: { list: (orgId: string) => ["numbers", orgId] as const },
  /** Balance, prices and charges; the org's own SIP lines. */
  billing: { detail: (orgId: string) => ["billing", orgId] as const },
  trunks: {
    list: (orgId: string) => ["trunks", orgId] as const,
    state: (orgId: string, trunkId: string) => ["trunks", orgId, trunkId, "state"] as const,
  },

  developers: {
    apiKeys: (orgId: string) => ["api-keys", orgId] as const,
    webhooks: (orgId: string) => ["webhooks", orgId] as const,
    deliveries: (orgId: string) => ["deliveries", orgId] as const,
    delivery: (orgId: string, deliveryId: string) => ["delivery", orgId, deliveryId] as const,
  },

  /** The platform console. Invalidate `qk.admin.all` after any admin action: every console screen refreshes. */
  admin: {
    all: ["admin"] as const,
    overview: ["admin", "overview"] as const,
    health: ["admin", "health"] as const,
    liveCalls: ["admin", "live-calls"] as const,
    calls: (p: Params) => ["admin", "calls", p] as const,
    quality: (p: Params) => ["admin", "quality", p] as const,
    orgs: (p: Params = {}) => ["admin", "orgs", p] as const,
    org: (orgId: string) => ["admin", "org", orgId] as const,
    users: (p: Params) => ["admin", "users", p] as const,
    user: (userId: string) => ["admin", "user", userId] as const,
    audit: (p: Params) => ["admin", "audit", p] as const,
    authEvents: (p: Params) => ["admin", "auth-events", p] as const,
    campaigns: (status: string) => ["admin", "campaigns", status] as const,
    numbers: ["admin", "numbers"] as const,
    rates: ["admin", "rates"] as const,
    orgBilling: (orgId: string) => ["admin", "org-billing", orgId] as const,
  },
};
