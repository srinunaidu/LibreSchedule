// SPDX-License-Identifier: Apache-2.0
/**
 * Single source of truth for every user-visible string (English v1).
 *
 * AC-B03-13: components must not hardcode user-facing text — import it here.
 * The `strings.test.ts` guard scans component sources and fails if a new
 * literal appears that is not in this catalog.
 */
export const strings = {
  app: {
    name: "LibreSchedule",
    tagline: "Self-hosted workforce scheduling",
  },

  roles: {
    admin: "Administrator",
    analyst: "Analyst",
    ess: "Employee self-service",
  },

  nav: {
    dashboard: "Dashboard",
    mySchedule: "My schedule",
    users: "Users & invitations",
    sectionPlanning: "Planning",
    sectionPeople: "People",
    sectionOrganisation: "Organisation",
    sectionAdministration: "Administration",
  },

  home: {
    dashboardPlaceholder: "Dashboard content arrives in a later release.",
    mySchedulePlaceholder: "My schedule arrives in a later release.",
  },

  topbar: {
    notifications: "Notifications",
    openMenu: "Open user menu",
    profile: "Profile",
    changePassword: "Change password",
    signOut: "Sign out",
  },

  common: {
    loading: "Loading…",
    retry: "Retry",
    cancel: "Cancel",
    save: "Save",
    submit: "Submit",
    copy: "Copy",
    copied: "Copied",
    close: "Close",
    back: "Back",
    goHome: "Go to your home",
    next: "Next",
    previous: "Previous",
    search: "Search",
    email: "Email",
    password: "Password",
    role: "Role",
    status: "Status",
    name: "Name",
    active: "Active",
    inactive: "Inactive",
    actions: "Actions",
    show: "Show",
    hide: "Hide",
    skipToContent: "Skip to content",
    confirm: "Confirm",
    errorSummaryTitle: "Please fix the following issues",
    referenceIdLabel: "Reference",
  },

  signIn: {
    title: "Sign in",
    subtitle: "Sign in to your workspace",
    emailLabel: "Email",
    passwordLabel: "Password",
    showPassword: "Show password",
    hidePassword: "Hide password",
    submit: "Sign in",
    forgotPassword: "Forgot password?",
    invalidCredentials: "Invalid email or password.",
    rateLimited: "Too many attempts. Try again in a moment.",
    rateLimitedMinutes: "Too many attempts. Try again in {n} minutes.",
    accountLocked: "Account locked due to repeated failed sign-ins. Try again later.",
    sessionExpired: "Your session expired. Sign in again.",
    passwordChangeRequired: "You must set a new password before continuing.",
  },

  forgotPassword: {
    title: "Forgot password",
    message: "Ask your Admin to send you a password reset link. No email is sent in this version.",
    backToSignIn: "Back to sign in",
  },

  changePassword: {
    title: "Set a new password",
    mustChangeBanner: "You must set a new password before continuing.",
    currentPasswordLabel: "Current password",
    newPasswordLabel: "New password",
    currentPasswordRequired: "Enter your current password.",
    newPasswordRequired: "Enter a new password.",
    passwordTooShort: "Password must be at least 12 characters.",
    passwordTooCommon: "That password is too common. Choose another.",
    currentIncorrect: "Current password is incorrect.",
    submit: "Set password",
    success: "Password updated.",
  },

  acceptInvite: {
    title: "Set your password",
    subtitle: "Set a password to finish creating your account.",
    newPasswordLabel: "New password",
    submit: "Set password and sign in",
    invalidToken: "This invite link is invalid, already used, or has expired.",
  },

  acceptReset: {
    title: "Reset your password",
    subtitle: "Choose a new password for your account.",
    newPasswordLabel: "New password",
    submit: "Set password and sign in",
    invalidToken: "This reset link is invalid, already used, or has expired.",
  },

  users: {
    title: "Users & invitations",
    description: "Manage who can sign in and what they can do.",
    inviteUser: "Invite user",
    createUser: "Add user",
    searchPlaceholder: "Search by email or name",
    allRoles: "All roles",
    allStatuses: "All statuses",
    empty: "No users yet. Invite someone to get started.",
    noMatch: "No users match your search.",
    error: "Could not load users.",
    loading: "Loading users…",
    emailLabel: "Email",
    nameLabel: "Display name",
    roleLabel: "Role",
    statusLabel: "Status",
    lastLogin: "Last sign-in",
    neverSignedIn: "Never",
    actions: "Actions",
    edit: "Edit",
    invite: "Invite",
    resetPassword: "Reset password",
    deactivate: "Deactivate",
    activate: "Activate",
    activeStatus: "Active",
    inactiveStatus: "Deactivated",
    pageInfo: "Showing {from}–{to} of {total}",
    inviteLinkTitle: "Invite link",
    inviteLinkIntro: "Copy this one-time link and share it out of band. It is shown only once.",
    resetLinkTitle: "Reset link",
    resetLinkIntro: "Copy this one-time link and share it out of band. It is shown only once.",
    expiresAt: "Expires {date}",
    created: "User created. Send the invite link to {email}.",
    emailExists: "A user with this email already exists.",
    deactivateConfirm: "Deactivate {email}? They will be signed out immediately.",
    lastAdminBlocked: "You cannot deactivate or demote the last active administrator.",
    roleChangeSaved: "Role updated.",
    activationSaved: "Status updated.",
    nameSaved: "Name updated.",
    resetIssued: "Reset link created. Share it with {email}.",
    inviteIssued: "Invite link created. Share it with {email}.",
    editTitle: "Edit user",
    save: "Save changes",
    backToList: "Back to users",
    confirmDeactivate: "Deactivate user",
  },

  errors: {
    forbiddenTitle: "You don't have access",
    forbiddenBody: "You do not have permission to view this page.",
    notFoundTitle: "Page not found",
    notFoundBody: "The page you were looking for does not exist or may have moved.",
    serverErrorTitle: "Something went wrong",
    serverErrorBody: "An unexpected error occurred. Reference the id below when contacting support.",
    referenceId: "Reference",
  },
} as const;

export type Strings = typeof strings;

/** Interpolate `{key}` placeholders in a string-catalog template (English v1). */
export function t(template: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce(
    (acc, [key, value]) => acc.replaceAll(`{${key}}`, String(value)),
    template,
  );
}
