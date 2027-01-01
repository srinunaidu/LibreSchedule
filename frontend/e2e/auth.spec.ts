import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const ADMIN_EMAIL = process.env.E2E_ADMIN_EMAIL ?? "admin@example.com";
const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "ChangeMeNow!123"; // must be >=12 chars
const ADMIN_NEW_PASSWORD = process.env.E2E_ADMIN_NEW_PASSWORD ?? "NewAdminPass!123";

// Mutable so a Playwright retry of this serial group (which re-runs from test 1
// after a DB-mutating success) can sign in with the already-rotated password.
let adminPassword = ADMIN_PASSWORD;

async function apiLogin(request: APIRequestContext, email: string, password: string) {
  const res = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(res.ok()).toBeTruthy();
  const csrf = await request.get("/api/v1/auth/csrf");
  expect(csrf.ok()).toBeTruthy();
  const csrfToken = (await csrf.json()).csrf_token as string;
  return { csrfToken };
}

async function apiCreateUser(
  request: APIRequestContext,
  csrfToken: string,
  body: { email: string; role_code: string; display_name?: string },
) {
  const res = await request.post("/api/v1/users", {
    data: body,
    headers: { "X-CSRF-Token": csrfToken },
  });
  expect(res.status()).toBe(201);
  return (await res.json()) as { id: number; email: string };
}

async function apiInviteUser(request: APIRequestContext, csrfToken: string, userId: number) {
  const res = await request.post(`/api/v1/users/${userId}/invite`, {
    headers: { "X-CSRF-Token": csrfToken },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()) as { token: string; expires_at: string };
}

async function signInUI(page: Page, email: string, password: string) {
  await page.goto("/signin");
  await expect(page.getByLabel("Email")).toBeVisible({ timeout: 15_000 });
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

async function signInAdmin(page: Page): Promise<"change" | "dashboard"> {
  await signInUI(page, ADMIN_EMAIL, adminPassword);
  const change = page.getByRole("heading", { name: "Set a new password" });
  const dash = page.getByRole("heading", { name: "Dashboard", level: 2 });
  const wrong = page.getByRole("alert");

  try {
    await expect(change.or(dash)).toBeVisible({ timeout: 15_000 });
  } catch {
    // A previous serial attempt may have rotated the password before a later
    // flake caused a retry (Playwright retries the whole serial group).
    if (adminPassword !== ADMIN_NEW_PASSWORD && (await wrong.isVisible())) {
      adminPassword = ADMIN_NEW_PASSWORD;
      await page.getByLabel("Password", { exact: true }).fill(adminPassword);
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(change.or(dash)).toBeVisible({ timeout: 15_000 });
    } else {
      throw new Error("Admin sign-in did not reach change-password or dashboard");
    }
  }
  return (await change.isVisible()) ? "change" : "dashboard";
}

test.describe.serial("B03 web shell", () => {
  test("sign-in → forced change → dashboard (AC-B03-3/5/6/15)", async ({ page }) => {
    const outcome = await signInAdmin(page);

    if (outcome === "change") {
      // Forced-change gate (must_change_password user cannot reach other routes).
      await page.goto("/users");
      await expect(page.getByRole("heading", { name: "Set a new password" })).toBeVisible({
        timeout: 15_000,
      });

      await page.getByLabel("Current password").fill(ADMIN_PASSWORD);
      await page.getByLabel("New password", { exact: true }).fill(ADMIN_NEW_PASSWORD);
      await page.getByRole("button", { name: "Set password" }).click();
      adminPassword = ADMIN_NEW_PASSWORD;
    }

    // Admin lands on dashboard.
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Dashboard", level: 2 })).toBeVisible({
      timeout: 15_000,
    });
  });

  test("invite accept is single-use and lands on role home (AC-B03-8/10)", async ({
    page,
    request,
  }) => {
    // Seed an invited analyst via API (admin is now signed in with new password).
    const { csrfToken } = await apiLogin(request, ADMIN_EMAIL, adminPassword);
    const email = `analyst-${Date.now()}@example.com`;
    const user = await apiCreateUser(request, csrfToken, {
      email,
      role_code: "analyst",
      display_name: "Alex Analyst",
    });
    const invite = await apiInviteUser(request, csrfToken, user.id);

    // Accept invite.
    await page.goto(`/accept-invite?token=${encodeURIComponent(invite.token)}`);
    await expect(page.getByLabel("New password", { exact: true })).toBeVisible({
      timeout: 15_000,
    });
    await page.getByLabel("New password", { exact: true }).fill("InviteePass!1234");
    await page.getByRole("button", { name: "Set password and sign in" }).click();
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 }); // analyst home
    await expect(page.getByRole("heading", { name: "Dashboard", level: 2 })).toBeVisible({
      timeout: 15_000,
    });

    // Second use shows an error.
    await page.context().clearCookies();
    await page.goto(`/accept-invite?token=${encodeURIComponent(invite.token)}`);
    await expect(page.getByLabel("New password", { exact: true })).toBeVisible({
      timeout: 15_000,
    });
    await page.getByLabel("New password", { exact: true }).fill("AnotherPass!1234");
    await page.getByRole("button", { name: "Set password and sign in" }).click();
    await expect(page.getByRole("alert")).toContainText("invalid, already used, or has expired", {
      timeout: 15_000,
    });
  });

  test("role change / deactivate takes effect; deactivated user is signed out (AC-B03-9)", async ({
    request,
    browser,
  }) => {
    const { csrfToken } = await apiLogin(request, ADMIN_EMAIL, adminPassword);
    const email = `ess-${Date.now()}@example.com`;
    const user = await apiCreateUser(request, csrfToken, {
      email,
      role_code: "ess",
      display_name: "Eve ESS",
    });
    const invite = await apiInviteUser(request, csrfToken, user.id);

    // Accept invite as ESS in a fresh context.
    const ctx = await browser.newContext();
    const essPage = await ctx.newPage();
    await essPage.goto(`/accept-invite?token=${encodeURIComponent(invite.token)}`);
    await expect(essPage.getByLabel("New password", { exact: true })).toBeVisible({
      timeout: 15_000,
    });
    await essPage.getByLabel("New password", { exact: true }).fill("EssPassword!123");
    await essPage.getByRole("button", { name: "Set password and sign in" }).click();
    await expect(essPage).toHaveURL(/\/my-schedule$/, { timeout: 15_000 });

    // Admin changes role to analyst via API; fresh boot reflects new role home.
    const roleChange = await request.patch(`/api/v1/users/${user.id}`, {
      data: { role_code: "analyst" },
      headers: { "X-CSRF-Token": csrfToken },
    });
    expect(roleChange.ok()).toBeTruthy();
    await essPage.goto("/");
    await expect(essPage).toHaveURL(/\/dashboard$/, { timeout: 15_000 });

    // Admin deactivates the user via API.
    const deactivate = await request.patch(`/api/v1/users/${user.id}`, {
      data: { active: false },
      headers: { "X-CSRF-Token": csrfToken },
    });
    expect(deactivate.ok()).toBeTruthy();

    // Deactivated user's next request leads to sign-in (401 → session expired/redirect).
    await essPage.goto("/my-schedule");
    await expect(essPage).toHaveURL(/\/signin/, { timeout: 15_000 });
    await ctx.close();
  });

  test("session expiry redirects to sign-in with notice and return path (AC-B03-12)", async ({
    page,
  }) => {
    await signInUI(page, ADMIN_EMAIL, adminPassword);
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });
    await expect(page.getByRole("heading", { name: "Dashboard", level: 2 })).toBeVisible({
      timeout: 15_000,
    });

    // Simulate an expired session: drop the cookie, then trigger an in-app API call
    // via client-side navigation (a full reload would look like a fresh boot).
    const usersLink = page.getByRole("link", { name: "Users & invitations" });
    await expect(usersLink).toBeVisible({ timeout: 15_000 });
    await page.context().clearCookies();

    const usersListResponse = page.waitForResponse(
      (resp) =>
        resp.url().includes("/api/v1/users") &&
        resp.request().method() === "GET" &&
        resp.status() === 401,
      { timeout: 15_000 },
    );
    await usersLink.click();
    await usersListResponse;

    // The users page fires a list request on mount; the 401 triggers the
    // session-expired redirect. Allow extra time for lazy route + API round trip.
    await expect(page).toHaveURL(/\/signin\?next=%2Fusers/, { timeout: 15_000 });
    await expect(page.getByRole("alert")).toContainText("session expired", { timeout: 15_000 });
  });
});
