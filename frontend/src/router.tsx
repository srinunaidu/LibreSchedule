// SPDX-License-Identifier: Apache-2.0
import { Suspense, lazy, type ComponentType, type ReactElement } from "react";
import { Navigate, Outlet, createBrowserRouter } from "react-router";

import { asRoleCode } from "./api";
import { useAuth } from "./auth/AuthProvider";
import { PageLoader, RequireAuth, RequireRole, roleHome } from "./auth/guards";
import { AppShell } from "./components/AppShell";
import { strings } from "./i18n/strings";

// Route-level code splitting: heavy pages (and their API helpers/charts) are
// fetched on demand so the initial shell stays small.
const HomePage = lazy(() => import("./pages/HomePage").then((m) => ({ default: m.HomePage })));
const ComparePage = lazy(() =>
  import("./pages/ComparePage").then((m) => ({ default: m.ComparePage })),
);
const PublicDocsPage = lazy(() =>
  import("./pages/PublicDocsPage").then((m) => ({ default: m.PublicDocsPage })),
);
const SignupPage = lazy(() => import("./pages/SignupPage").then((m) => ({ default: m.SignupPage })));
const SignupReceivedPage = lazy(() =>
  import("./pages/SignupReceivedPage").then((m) => ({ default: m.SignupReceivedPage })),
);
const SignInPage = lazy(() => import("./pages/SignInPage").then((m) => ({ default: m.SignInPage })));
const ForgotPasswordPage = lazy(() =>
  import("./pages/ForgotPasswordPage").then((m) => ({ default: m.ForgotPasswordPage })),
);
const AcceptTokenPage = lazy(() =>
  import("./pages/AcceptTokenPage").then((m) => ({ default: m.AcceptTokenPage })),
);
const ChangePasswordPage = lazy(() =>
  import("./pages/ChangePasswordPage").then((m) => ({ default: m.ChangePasswordPage })),
);
const ForbiddenPage = lazy(() =>
  import("./pages/ErrorPages").then((m) => ({ default: m.ForbiddenPage })),
);
const NotFoundPage = lazy(() =>
  import("./pages/ErrorPages").then((m) => ({ default: m.NotFoundPage })),
);
const ServerErrorPage = lazy(() =>
  import("./pages/ErrorPages").then((m) => ({ default: m.ServerErrorPage })),
);
const DashboardPage = lazy(() =>
  import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const MySchedulePage = lazy(() =>
  import("./pages/MySchedulePage").then((m) => ({ default: m.MySchedulePage })),
);
const EssAvailabilityPage = lazy(() =>
  import("./pages/EssAvailabilityPage").then((m) => ({ default: m.EssAvailabilityPage })),
);
const MyTimeOffPage = lazy(() =>
  import("./pages/MyTimeOffPage").then((m) => ({ default: m.MyTimeOffPage })),
);
const NotificationsPage = lazy(() =>
  import("./pages/NotificationsPage").then((m) => ({ default: m.NotificationsPage })),
);
const SwapsPlaceholderPage = lazy(() =>
  import("./pages/SwapsPlaceholderPage").then((m) => ({ default: m.SwapsPlaceholderPage })),
);
const ProfilePage = lazy(() =>
  import("./pages/ProfilePage").then((m) => ({ default: m.ProfilePage })),
);
const TimeOffReviewPage = lazy(() =>
  import("./pages/TimeOffReviewPage").then((m) => ({ default: m.TimeOffReviewPage })),
);
const ApprovalsInboxPage = lazy(() =>
  import("./pages/ApprovalsInboxPage").then((m) => ({ default: m.ApprovalsInboxPage })),
);
const OpenShiftsPage = lazy(() =>
  import("./pages/OpenShiftsPage").then((m) => ({ default: m.OpenShiftsPage })),
);
const UsersListPage = lazy(() =>
  import("./pages/UsersListPage").then((m) => ({ default: m.UsersListPage })),
);
const CreateUserPage = lazy(() =>
  import("./pages/CreateUserPage").then((m) => ({ default: m.CreateUserPage })),
);
const EditUserPage = lazy(() =>
  import("./pages/EditUserPage").then((m) => ({ default: m.EditUserPage })),
);
const AdminSignupRequestsPage = lazy(() =>
  import("./pages/AdminSignupRequestsPage").then((m) => ({ default: m.AdminSignupRequestsPage })),
);
const AdminCenterPage = lazy(() =>
  import("./pages/AdminCenterPage").then((m) => ({ default: m.AdminCenterPage })),
);
const SetupWizardPage = lazy(() =>
  import("./pages/SetupWizardPage").then((m) => ({ default: m.SetupWizardPage })),
);
const BackupsPage = lazy(() =>
  import("./pages/BackupsPage").then((m) => ({ default: m.BackupsPage })),
);
const AuditLogPage = lazy(() =>
  import("./pages/AuditLogPage").then((m) => ({ default: m.AuditLogPage })),
);
const ImportsPage = lazy(() => import("./pages/ImportsPage").then((m) => ({ default: m.ImportsPage })));
const SystemStatusPage = lazy(() =>
  import("./pages/SystemStatusPage").then((m) => ({ default: m.SystemStatusPage })),
);
const SettingsPage = lazy(() =>
  import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);
const JobRolesSkillsPage = lazy(() =>
  import("./pages/org/JobRolesSkillsPage").then((m) => ({ default: m.JobRolesSkillsPage })),
);
const ShiftBlocksPage = lazy(() =>
  import("./pages/org/ShiftBlocksPage").then((m) => ({ default: m.ShiftBlocksPage })),
);
const ShiftPatternsPage = lazy(() =>
  import("./pages/org/ShiftPatternsPage").then((m) => ({ default: m.ShiftPatternsPage })),
);
const ShiftTemplatesPage = lazy(() =>
  import("./pages/org/ShiftTemplatesPage").then((m) => ({ default: m.ShiftTemplatesPage })),
);
const SitesPage = lazy(() => import("./pages/org/SitesPage").then((m) => ({ default: m.SitesPage })));
const TeamsPage = lazy(() => import("./pages/org/TeamsPage").then((m) => ({ default: m.TeamsPage })));
const AssociatesPage = lazy(() =>
  import("./pages/workforce/AssociatesPage").then((m) => ({ default: m.AssociatesPage })),
);
const AssociateDetailPage = lazy(() =>
  import("./pages/workforce/AssociateDetailPage").then((m) => ({ default: m.AssociateDetailPage })),
);
const DemandGridPage = lazy(() =>
  import("./pages/DemandGridPage").then((m) => ({ default: m.DemandGridPage })),
);
const ForecastPage = lazy(() =>
  import("./pages/ForecastPage").then((m) => ({ default: m.ForecastPage })),
);
const HolidaysPage = lazy(() =>
  import("./pages/HolidaysPage").then((m) => ({ default: m.HolidaysPage })),
);

const SchedulesPage = lazy(() =>
  import("./pages/SchedulesPage").then((m) => ({ default: m.SchedulesPage })),
);
const ScheduleWeekViewPage = lazy(() =>
  import("./pages/ScheduleWeekViewPage").then((m) => ({ default: m.ScheduleWeekViewPage })),
);

const ReportsPage = lazy(() =>
  import("./pages/ReportsPage").then((m) => ({ default: m.ReportsPage })),
);
const InsightsPage = lazy(() =>
  import("./pages/InsightsPage").then((m) => ({ default: m.InsightsPage })),
);

const AutomationPage = lazy(() =>
  import("./pages/AutomationPage").then((m) => ({ default: m.AutomationPage })),
);
const ScheduleDetailPage = lazy(() =>
  import("./pages/ScheduleDetailPage").then((m) => ({ default: m.ScheduleDetailPage })),
);
const AdvancedScheduleEditorPage = lazy(() =>
  import("./pages/AdvancedScheduleEditorPage").then((m) => ({
    default: m.AdvancedScheduleEditorPage,
  })),
);
const ScheduleAuditPage = lazy(() =>
  import("./pages/ScheduleAuditPage").then((m) => ({ default: m.ScheduleAuditPage })),
);

function deferredElement(node: ReactElement): ReactElement {
  return <Suspense fallback={<PageLoader />}>{node}</Suspense>;
}

function deferred(Component: ComponentType): ReactElement {
  return deferredElement(<Component />);
}

function RoleRedirect() {
  const { user } = useAuth();
  return <Navigate to={user ? roleHome(asRoleCode(user.role_code)) : "/signin"} replace />;
}

export const router = createBrowserRouter([
  { path: "/", element: deferred(HomePage), handle: { title: strings.app.name } },
  { path: "/compare", element: deferred(ComparePage) },
  { path: "/docs", element: deferred(PublicDocsPage) },
  { path: "/signup", element: deferred(SignupPage) },
  { path: "/signup/received/:requestId", element: deferred(SignupReceivedPage) },
  { path: "/signin", element: deferred(SignInPage) },
  { path: "/forgot-password", element: deferred(ForgotPasswordPage) },
  { path: "/accept-invite", element: deferredElement(<AcceptTokenPage mode="invite" />) },
  { path: "/accept-reset", element: deferredElement(<AcceptTokenPage mode="reset" />) },
  { path: "/403", element: deferred(ForbiddenPage) },
  { path: "/404", element: deferred(NotFoundPage) },
  { path: "/500", element: deferred(ServerErrorPage) },
  {
    path: "/change-password",
    element: (
      <RequireAuth>
        {deferred(ChangePasswordPage)}
      </RequireAuth>
    ),
  },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      { path: "/home", element: <RoleRedirect /> },
      {
        path: "/dashboard",
        element: (
          <RequireRole role={["admin", "manager", "analyst"]}>
            {deferred(DashboardPage)}
          </RequireRole>
        ),
      },
      {
        path: "/my-schedule",
        element: <RequireRole role="ess">{deferred(MySchedulePage)}</RequireRole>,
      },
      {
        path: "/my-availability",
        element: <RequireRole role="ess">{deferred(EssAvailabilityPage)}</RequireRole>,
      },
      {
        path: "/me/time-off",
        element: <RequireRole role="ess">{deferred(MyTimeOffPage)}</RequireRole>,
      },
      {
        path: "/me/swaps",
        element: <RequireRole role="ess">{deferred(SwapsPlaceholderPage)}</RequireRole>,
      },
      {
        path: "/me/notifications",
        element: <RequireRole role="ess">{deferred(NotificationsPage)}</RequireRole>,
      },
      {
        path: "/me/profile",
        element: <RequireRole role="ess">{deferred(ProfilePage)}</RequireRole>,
      },
      {
        element: (
          <RequireRole role={["admin", "manager", "analyst"]}>
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/associates", element: deferred(AssociatesPage) },
          { path: "/associates/:employeeId", element: deferred(AssociateDetailPage) },
          { path: "/org/sites", element: deferred(SitesPage) },
          { path: "/org/teams", element: deferred(TeamsPage) },
          { path: "/org/job-roles-skills", element: deferred(JobRolesSkillsPage) },
          { path: "/org/shift-blocks", element: deferred(ShiftBlocksPage) },
          { path: "/org/shift-templates", element: deferred(ShiftTemplatesPage) },
          { path: "/org/shift-patterns", element: deferred(ShiftPatternsPage) },
          { path: "/holidays", element: deferred(HolidaysPage) },
          { path: "/demand", element: deferred(DemandGridPage) },
          { path: "/forecast", element: deferred(ForecastPage) },
          { path: "/schedules", element: deferred(SchedulesPage) },
          { path: "/schedules/view", element: deferred(ScheduleWeekViewPage) },
          { path: "/schedules/:scheduleId", element: deferred(ScheduleDetailPage) },
          { path: "/reports", element: deferred(ReportsPage) },
          { path: "/insights", element: deferred(InsightsPage) },
          { path: "/settings", element: deferred(SettingsPage) },
          { path: "/time-off", element: deferred(TimeOffReviewPage) },
          { path: "/approvals", element: deferred(ApprovalsInboxPage) },
          { path: "/open-shifts", element: deferred(OpenShiftsPage) },
        ],
      },
      {
        element: (
          <RequireRole role={["admin", "analyst"]}>
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/audit-log", element: deferred(AuditLogPage) },
          { path: "/system-status", element: deferred(SystemStatusPage) },
          { path: "/automation", element: deferred(AutomationPage) },
        ],
      },
      {
        element: (
          <RequireRole role={["admin", "manager"]}>
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/schedules/:scheduleId/editor", element: deferred(AdvancedScheduleEditorPage) },
        ],
      },
      {
        element: (
          <RequireRole role="admin">
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/imports", element: deferred(ImportsPage) },
          { path: "/users", element: deferred(UsersListPage) },
          { path: "/users/new", element: deferred(CreateUserPage) },
          { path: "/users/:userId", element: deferred(EditUserPage) },
          { path: "/admin/center", element: deferred(AdminCenterPage) },
          { path: "/admin/schedule-audit", element: deferred(ScheduleAuditPage) },
          { path: "/admin/signup-requests", element: deferred(AdminSignupRequestsPage) },
          { path: "/setup", element: deferred(SetupWizardPage) },
          { path: "/backups", element: deferred(BackupsPage) },
        ],
      },
    ],
  },
  { path: "*", element: deferred(NotFoundPage) },
]);
