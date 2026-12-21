import path from "path";

import { Browser, expect, Page, test } from "@playwright/test";

import { DASHBOARD_TIMEOUT, registerNewAccount, uniqueEmail } from "./helpers";

// Module 12 against the live Neon database: invitations, role enforcement
// in the UI, role changes, audit log, password change, and multi-org
// switching. Serial: later steps reuse the owner/invitee from earlier ones.
test.describe.configure({ mode: "serial" });

const PASSWORD = "correct-horse-battery-staple";

async function newPage(browser: Browser): Promise<Page> {
  // A separate context = a separate localStorage, i.e. a different person.
  const context = await browser.newContext();
  return context.newPage();
}

async function createInviteLink(owner: Page, email: string, role: string): Promise<string> {
  await owner.goto("/dashboard/team");
  await owner.getByTestId("invite-email-input").fill(email);
  await owner.getByTestId("invite-role-select").selectOption(role);
  await owner.getByTestId("invite-button").click();
  const link = owner.getByTestId("invite-link");
  await expect(link).toBeVisible();
  return link.inputValue();
}

test.describe("team management and roles against the real database", () => {
  let owner: Page;
  let invitee: Page;
  const ownerEmail = uniqueEmail("e2e-team-owner");
  const inviteeEmail = uniqueEmail("e2e-team-invitee");

  test.beforeAll(async ({ browser }) => {
    owner = await newPage(browser);
    await registerNewAccount(owner, ownerEmail);
    await expect(owner).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
  });

  test.afterAll(async () => {
    await owner?.context().close();
    await invitee?.context().close();
  });

  test("owner sees their role and the admin-only audit log link", async () => {
    await expect(owner.getByTestId("current-role")).toHaveText("owner");
    await expect(owner.getByTestId("nav-audit")).toBeVisible();
    await owner.getByTestId("nav-team").click();
    await expect(owner.getByTestId("member-row")).toHaveCount(1);
  });

  test("an invited person joins through the link as a viewer, without creating their own org", async ({ browser }) => {
    const link = await createInviteLink(owner, inviteeEmail, "viewer");
    await expect(owner.getByTestId("invitation-status").first()).toContainText("pending");

    invitee = await newPage(browser);
    await invitee.goto(link);
    await expect(invitee.getByTestId("invite-summary")).toContainText("viewer");
    await invitee.getByTestId("invite-register-link").click();

    await expect(invitee.getByTestId("register-subtitle")).toContainText("join the organization");
    await expect(invitee.getByTestId("organization_name")).toHaveCount(0);
    await expect(invitee.getByTestId("email")).toHaveValue(inviteeEmail);
    await invitee.getByTestId("full_name").fill("Invited Viewer");
    await invitee.getByTestId("password").fill(PASSWORD);
    await invitee.getByTestId("submit").click();

    await expect(invitee).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });
    await expect(invitee.getByTestId("current-role")).toHaveText("viewer");
    await expect(invitee.getByTestId("org-name")).toHaveText("Acme E2E Corp");
  });

  test("a viewer cannot upload and does not see the audit log", async () => {
    await expect(invitee.getByTestId("nav-audit")).toHaveCount(0);
    await invitee.goto("/dashboard/datasets");
    await expect(invitee.getByTestId("upload-not-permitted")).toBeVisible();
    await expect(invitee.getByTestId("dataset-dropzone")).toHaveCount(0);
  });

  test("owner promotes the viewer to analyst, and the invitee can then upload", async () => {
    await owner.goto("/dashboard/team");
    const row = owner.locator(`[data-testid="member-row"][data-email="${inviteeEmail}"]`);
    await row.getByTestId("member-role-select").selectOption("analyst");
    await expect(owner.getByText(`${inviteeEmail} is now analyst`)).toBeVisible();

    // The dashboard re-fetches /auth/me on load, so a reload picks up the new role.
    await invitee.reload();
    await expect(invitee.getByTestId("current-role")).toHaveText("analyst");
    await invitee.getByTestId("dataset-file-input").setInputFiles(path.join(__dirname, "fixtures", "sample-sales.csv"));
    await expect(invitee.getByText(/Imported \d+ rows/i)).toBeVisible({ timeout: 30_000 });
  });

  test("the audit log shows who did what", async () => {
    await owner.goto("/dashboard/audit");
    const actions = owner.getByTestId("audit-action");
    await expect(actions.first()).toBeVisible();
    const all = await actions.allTextContents();
    for (const expected of ["dataset.uploaded", "member.role_changed", "member.joined", "invitation.created"]) {
      expect(all).toContain(expected);
    }
    await owner.getByTestId("audit-filter").selectOption("member");
    await expect(owner.getByTestId("audit-row")).toHaveCount(2); // joined + role_changed
  });

  test("changing password rejects a wrong current password and accepts the right one", async () => {
    await invitee.goto("/dashboard/account");
    await invitee.getByTestId("current_password").fill("definitely-not-it");
    await invitee.getByTestId("new_password").fill("a-brand-new-password");
    await invitee.getByTestId("confirm_password").fill("a-brand-new-password");
    await invitee.getByTestId("change-password-button").click();
    await expect(invitee.getByText("Current password is incorrect")).toBeVisible();

    await invitee.getByTestId("current_password").fill(PASSWORD);
    await invitee.getByTestId("change-password-button").click();
    await expect(invitee.getByText("Password changed")).toBeVisible();
  });

  test("an existing user accepts an invite and can switch between organizations", async ({ browser }) => {
    test.setTimeout(90_000); // registers a second account, then invites and accepts
    const otherEmail = uniqueEmail("e2e-team-existing");
    const other = await newPage(browser);
    await registerNewAccount(other, otherEmail);
    await expect(other).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    const link = await createInviteLink(owner, otherEmail, "analyst");
    await other.goto(link);
    await other.getByTestId("accept-invite-button").click();
    await expect(other).toHaveURL(/\/dashboard$/, { timeout: DASHBOARD_TIMEOUT });

    const switcher = other.getByTestId("org-switcher");
    await expect(switcher.locator("option")).toHaveCount(2);
    await expect(other.getByTestId("current-role")).toHaveText("analyst"); // switched to the org just joined
    const ownOrgValue = await switcher.locator("option").nth(0).getAttribute("value");
    const joinedOrgValue = await switcher.inputValue();
    await switcher.selectOption(ownOrgValue === joinedOrgValue ? { index: 1 } : { index: 0 });
    await expect(other.getByTestId("current-role")).toHaveText("owner");
    await other.context().close();
  });

  test("owner removes a member, who then loses access", async () => {
    owner.once("dialog", (d) => d.accept()); // the "Remove …?" confirmation
    await owner.goto("/dashboard/team");
    const row = owner.locator(`[data-testid="member-row"][data-email="${inviteeEmail}"]`);
    await row.getByTestId("remove-member-button").click();
    await expect(row).toHaveCount(0);

    await invitee.reload();
    await expect(invitee.getByTestId("no-organization")).toBeVisible();
  });
});
