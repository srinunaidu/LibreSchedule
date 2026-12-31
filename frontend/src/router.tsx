// SPDX-License-Identifier: Apache-2.0
import { Navigate, Outlet, createBrowserRouter } from "react-router";

import { asRoleCode } from "./api";
import { useAuth } from "./auth/AuthProvider";
import { RequireAuth, RequireRole, roleHome } from "./auth/guards";
import { AppShell } from "./components/AppShell";
import { AcceptTokenPage } from "./pages/AcceptTokenPage";
import { AdminSignupRequestsPage } from "./pages/AdminSignupRequestsPage";
import { ChangePasswordPage } from "./pages/ChangePasswordPage";
import { CreateUserPage } from "./pages/CreateUserPage";
import { DashboardPage } from "./pages/DashboardPage";
import { EditUserPage } from "./pages/EditUserPage";
import { ForbiddenPage, NotFoundPage, ServerErrorPage } from "./pages/ErrorPages";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { HomePage } from "./pages/HomePage";
import { MySchedulePage } from "./pages/MySchedulePage";
import { EssAvailabilityPage } from "./pages/EssAvailabilityPage";
import { MyTimeOffPage } from "./pages/MyTimeOffPage";
import { TimeOffReviewPage } from "./pages/TimeOffReviewPage";
import { SignInPage } from "./pages/SignInPage";
import { SignupPage } from "./pages/SignupPage";
import { SignupReceivedPage } from "./pages/SignupReceivedPage";
import { UsersListPage } from "./pages/UsersListPage";

import { JobRolesSkillsPage } from "./pages/org/JobRolesSkillsPage";
import { ShiftBlocksPage } from "./pages/org/ShiftBlocksPage";
import { ShiftPatternsPage } from "./pages/org/ShiftPatternsPage";
import { ShiftTemplatesPage } from "./pages/org/ShiftTemplatesPage";
import { SitesPage } from "./pages/org/SitesPage";
import { TeamsPage } from "./pages/org/TeamsPage";
import { AssociatesPage } from "./pages/workforce/AssociatesPage";
import { AssociateDetailPage } from "./pages/workforce/AssociateDetailPage";
import { DemandGridPage } from "./pages/DemandGridPage";
import { ForecastPage } from "./pages/ForecastPage";
import { HolidaysPage } from "./pages/HolidaysPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SetupWizardPage } from "./pages/SetupWizardPage";
import { AuditLogPage } from "./pages/AuditLogPage";
import { BackupsPage } from "./pages/BackupsPage";
import { ImportsPage } from "./pages/ImportsPage";
import { SystemStatusPage } from "./pages/SystemStatusPage";

function RoleRedirect() {
  const { user } = useAuth();
  return <Navigate to={user ? roleHome(asRoleCode(user.role_code)) : "/signin"} replace />;
}

export const router = createBrowserRouter([
  { path: "/", element: <HomePage /> },
  { path: "/signup", element: <SignupPage /> },
  { path: "/signup/received/:requestId", element: <SignupReceivedPage /> },
  { path: "/signin", element: <SignInPage /> },
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  { path: "/accept-invite", element: <AcceptTokenPage mode="invite" /> },
  { path: "/accept-reset", element: <AcceptTokenPage mode="reset" /> },
  { path: "/403", element: <ForbiddenPage /> },
  { path: "/404", element: <NotFoundPage /> },
  { path: "/500", element: <ServerErrorPage /> },
  {
    path: "/change-password",
    element: (
      <RequireAuth>
        <ChangePasswordPage />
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
          <RequireRole role={["admin", "analyst"]}>
            <DashboardPage />
          </RequireRole>
        ),
      },
      {
        path: "/my-schedule",
        element: (
          <RequireRole role="ess">
            <MySchedulePage />
          </RequireRole>
        ),
      },
      {
        path: "/my-availability",
        element: (
          <RequireRole role="ess">
            <EssAvailabilityPage />
          </RequireRole>
        ),
      },
      {
        path: "/me/time-off",
        element: (
          <RequireRole role="ess">
            <MyTimeOffPage />
          </RequireRole>
        ),
      },
      {
        element: (
          <RequireRole role={["admin", "analyst"]}>
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/associates", element: <AssociatesPage /> },
          { path: "/associates/:employeeId", element: <AssociateDetailPage /> },
          { path: "/org/sites", element: <SitesPage /> },
          { path: "/org/teams", element: <TeamsPage /> },
          { path: "/org/job-roles-skills", element: <JobRolesSkillsPage /> },
          { path: "/org/shift-blocks", element: <ShiftBlocksPage /> },
          { path: "/org/shift-templates", element: <ShiftTemplatesPage /> },
          { path: "/org/shift-patterns", element: <ShiftPatternsPage /> },
          { path: "/holidays", element: <HolidaysPage /> },
          { path: "/demand", element: <DemandGridPage /> },
          { path: "/forecast", element: <ForecastPage /> },
          { path: "/settings", element: <SettingsPage /> },
          { path: "/time-off", element: <TimeOffReviewPage /> },
          { path: "/audit-log", element: <AuditLogPage /> },
          { path: "/imports", element: <ImportsPage /> },
          { path: "/system-status", element: <SystemStatusPage /> },
        ],
      },
      {
        element: (
          <RequireRole role="admin">
            <Outlet />
          </RequireRole>
        ),
        children: [
          { path: "/users", element: <UsersListPage /> },
          { path: "/users/new", element: <CreateUserPage /> },
          { path: "/users/:userId", element: <EditUserPage /> },
          { path: "/admin/signup-requests", element: <AdminSignupRequestsPage /> },
          { path: "/setup", element: <SetupWizardPage /> },
          { path: "/backups", element: <BackupsPage /> },
        ],
      },
    ],
  },
  { path: "*", element: <NotFoundPage /> },
]);
