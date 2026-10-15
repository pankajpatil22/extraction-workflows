import { test, expect, type Page } from "@playwright/test";
async function login(page: Page, token: string) {
  await page.goto("/");
  await page.getByLabel("Access token", { exact: true }).fill(token);
  await page.getByRole("button", { name: "Connect to workspace" }).click();
  await expect(
    page.getByRole("heading", {
      name: "Configure Button Workflow",
      exact: true,
    }),
  ).toBeVisible();
  await page
    .locator(".sidebar")
    .getByRole("button", { name: "Connection Demo", exact: true })
    .click();
}
test("one button executes Temporal, prefills counts, saves and survives browser reload", async ({
  browser,
}) => {
  test.skip(
    !process.env.ADMIN_TOKEN || !process.env.PROFESSIONAL_TOKEN,
    "Requires signed backend identities",
  );
  const admin = await browser.newPage({
    viewport: { width: 1550, height: 1100 },
  });
  await login(admin, process.env.ADMIN_TOKEN!);
  await admin
    .getByRole("button", {
      name: "Create demo workflow and button",
      exact: true,
    })
    .click();
  await expect(
    admin.getByRole("button", {
      name: "Extract counts & prefill form",
      exact: true,
    }),
  ).toBeVisible();
  const professional = await browser.newPage({
    viewport: { width: 1550, height: 1100 },
  });
  await login(professional, process.env.PROFESSIONAL_TOKEN!);
  await professional
    .getByRole("button", { name: "Extract counts & prefill form", exact: true })
    .click();
  await expect(
    professional.getByRole("button", {
      name: "Approve evidence and continue",
      exact: true,
    }),
  ).toBeVisible({ timeout: 60000 });
  await professional
    .getByRole("button", { name: "Approve evidence and continue", exact: true })
    .click();
  await expect(
    professional.getByRole("button", {
      name: "Accept and save prefilled form",
      exact: true,
    }),
  ).toBeEnabled({ timeout: 60000 });
  await expect(
    professional.getByLabel("UST 0-1/8 mile", { exact: true }),
  ).toHaveValue("0");
  await expect(
    professional.getByLabel("UST 1/8-1/4 mile", { exact: true }),
  ).toHaveValue("2");
  await expect(
    professional.getByLabel("LUST 0-1/8 mile", { exact: true }),
  ).toHaveValue("1");
  await expect(
    professional.getByLabel("LUST 1/8-1/4 mile", { exact: true }),
  ).toHaveValue("0");
  await professional
    .getByRole("button", {
      name: "Accept and save prefilled form",
      exact: true,
    })
    .click();
  await expect(
    professional.getByRole("heading", {
      name: "Saved accepted values",
      exact: true,
    }),
  ).toBeVisible();
  await professional.reload();
  await expect(
    professional.getByRole("heading", {
      name: "Saved accepted values",
      exact: true,
    }),
  ).toBeVisible();
  const data = await professional.evaluate(async () => {
    const r = await fetch("/api/v1/connection-demo", {
      headers: {
        Authorization: "Bearer " + sessionStorage.getItem("fliptype-token"),
      },
    });
    if (!r.ok) throw Error("Could not read demo state");
    return r.json();
  });
  expect(data.execution.status).toBe("completed");
  expect(data.execution.data.workflow_id).toBe(data.workflow.id);
  expect(data.activities).toHaveLength(6);
  expect(data.accepted_form.revision_id).toBeTruthy();
  expect(data.report.data.revision).toBe(2);
  await professional.screenshot({
    path: "/tmp/fliptype-connection-demo.png",
    fullPage: true,
  });
  await admin.close();
  await professional.close();
});
