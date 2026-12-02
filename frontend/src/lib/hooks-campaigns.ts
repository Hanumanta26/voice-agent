/** Roles that may create and run campaigns and edit the do-not-call list (matches the API). */
export function canManageCampaigns(role: string | undefined): boolean {
  return role === "OWNER" || role === "ADMIN" || role === "CAMPAIGN_MANAGER";
}
