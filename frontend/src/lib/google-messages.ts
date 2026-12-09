const messages: Record<string, string> = {
  EXPIRED: "This sign-in request expired. Start again.",
  LINK_EXPIRED: "This link expired. Start Google sign-in again.",
  CANCELLED: "Google sign-in was cancelled.",
  SIGNUP_CLOSED: "Sign-up is not open yet.",
  CHANGE_PASSWORD: "Sign in with your password and change it before linking Google.",
  DISABLED: "Your account is disabled. Contact your administrator.",
  ADMIN_PASSWORD: "Administrators sign in with a password.",
  GOOGLE_UNAVAILABLE: "Google sign-in is currently unavailable.",
  PASSWORD: "Wrong email or password.",
  LOCKED: "Your account is temporarily locked.",
  RATE_LIMIT: "Too many attempts. Please try again later.",
};
export function googleMessage(reason?: string) {
  return reason ? messages[reason] || "Sign-in could not be completed. Please start again." : "";
}
