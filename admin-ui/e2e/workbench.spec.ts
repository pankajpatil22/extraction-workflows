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
}
async function nav(page: Page, name: string) {
  await page
    .locator(".sidebar")
    .getByRole("button", { name, exact: true })
    .click();
}
async function configure(page: Page, button: string) {
  await nav(page, "Configure Button Workflow");
  await page
    .getByLabel("Registered button", { exact: true })
    .selectOption({ label: button });
}

test("administrator configures two real actions; professional reviews and accepts revision-aware outputs", async ({
  browser,
}) => {
  test.skip(
    !process.env.ADMIN_TOKEN || !process.env.PROFESSIONAL_TOKEN,
    "Requires explicit backend-issued admin and professional tokens",
  );
  const admin = await browser.newPage({
    viewport: { width: 1550, height: 1050 },
  });
  await login(admin, process.env.ADMIN_TOKEN!);
  await admin.getByRole("button", { name: "Load Section 6.1 example" }).click();
  await expect(
    admin.getByLabel("Registered button", { exact: true }),
  ).toContainText("Extract Database Counts");
  await nav(admin, "Professional Workbench");
  await admin
    .getByRole("button", { name: "Create authorized demo report" })
    .click();
  await expect(admin.getByLabel("Test report", { exact: true })).toContainText(
    "Synthetic Section 6.1 test report",
  );
  await configure(admin, "Extract Database Counts");
  await admin.getByRole("button", { name: "Open workflow designer" }).click();
  await expect(admin.getByTestId("workflow-canvas")).toBeVisible();
  await expect(admin.locator(".react-flow__node")).toHaveCount(6);
  await admin
    .locator(".library")
    .getByRole("button", { name: "control.condition", exact: true })
    .click();
  await expect(admin.locator(".react-flow__node")).toHaveCount(7);
  await admin
    .locator(".properties")
    .getByRole("button", { name: "Delete", exact: true })
    .click();
  await expect(admin.locator(".react-flow__node")).toHaveCount(6);
  await admin.getByRole("button", { name: "Save draft", exact: true }).click();
  await expect(admin.getByRole("status")).toContainText("Draft saved");
  await admin.reload();
  await expect(admin.locator(".react-flow__node")).toHaveCount(6);
  await admin
    .getByRole("button", { name: "Publish version", exact: true })
    .click();
  await expect(admin.getByRole("status")).toContainText(
    "Immutable workflow version published",
  );
  await configure(admin, "Extract Database Counts");
  await admin
    .getByRole("button", { name: "Activate button binding", exact: true })
    .click();
  await expect(admin.getByRole("status")).toContainText(
    "binding revision activated",
  );
  await nav(admin, "Prompt Assets");
  await admin
    .getByRole("button", { name: "Publish saved prompt", exact: true })
    .click();
  await expect(admin.getByRole("status")).toContainText(
    "Prompt version published",
  );
  await configure(admin, "Generate Factual Discussion");
  await admin.getByRole("button", { name: "Open workflow designer" }).click();
  await admin
    .getByRole("button", { name: "Publish version", exact: true })
    .click();
  await expect(admin.getByRole("status")).toContainText(
    "Immutable workflow version published",
  );
  await configure(admin, "Generate Factual Discussion");
  await admin
    .getByRole("button", { name: "Activate button binding", exact: true })
    .click();
  await expect(admin.getByRole("status")).toContainText(
    "binding revision activated",
  );
  await admin.evaluate(() => window.scrollTo(0, 0));
  await admin.screenshot({
    path: "/tmp/fliptype-admin-configured.png",
    fullPage: true,
  });
  // A separate browser session receives a professional token, not UI role impersonation.
  const professional = await browser.newPage({
    viewport: { width: 1550, height: 1050 },
  });
  await login(professional, process.env.PROFESSIONAL_TOKEN!);
  await expect(
    professional.getByText(
      "Only internal platform administrators can configure and activate workflows.",
    ),
  ).toBeVisible();
  await nav(professional, "Professional Workbench");
  await professional
    .getByRole("button", { name: "Use marked synthetic PDF", exact: true })
    .click();
  await expect(
    professional.getByRole("button", {
      name: "Run Extract Database Counts",
      exact: true,
    }),
  ).toBeEnabled();
  await professional
    .getByRole("button", { name: "Run Extract Database Counts", exact: true })
    .click();
  await expect(
    professional.getByRole("button", {
      name: "Review extracted evidence",
      exact: true,
    }),
  ).toBeVisible();
  await professional
    .getByRole("button", { name: "Review extracted evidence", exact: true })
    .click();
  await professional
    .getByRole("button", { name: /Evidence review/ })
    .first()
    .click();
  await expect(
    professional.getByRole("heading", {
      name: "Review source-backed candidate values",
    }),
  ).toBeVisible();
  await expect(professional.locator(".evidence-card")).toContainText("UST");
  await expect(
    professional.getByRole("cell", { name: "0", exact: true }),
  ).toHaveCount(2);
  await professional
    .getByLabel("Review explanation")
    .fill("Verified UST 0/2 and LUST 1/0 against synthetic PDF evidence.");
  await professional
    .getByRole("button", { name: "Approve evidence", exact: true })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Review decision committed",
  );
  await nav(professional, "Professional Workbench");
  const counts = professional
    .locator("article.proposal")
    .filter({
      has: professional.getByRole("heading", {
        name: "radius.extract_counts",
        exact: true,
      }),
    });
  await expect(counts).toBeVisible();
  await counts
    .getByRole("button", { name: "Accept into test report", exact: true })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Professional acceptance recorded",
  );
  await expect(
    professional.getByRole("button", {
      name: "Run Generate Factual Discussion",
      exact: true,
    }),
  ).toBeEnabled();
  await professional
    .getByRole("button", {
      name: "Run Generate Factual Discussion",
      exact: true,
    })
    .click();
  await expect(
    professional
      .locator(".panel")
      .filter({
        has: professional.getByRole("heading", {
          name: "Generate factual discussion",
          exact: true,
        }),
      })
      .getByText("completed", { exact: true }),
  ).toBeVisible();
  await nav(professional, "Professional Workbench");
  const discussion = professional
    .locator("article.proposal")
    .filter({
      has: professional.getByRole("heading", {
        name: "radius.generate_discussion",
        exact: true,
      }),
    });
  await expect(discussion).toContainText("Synthetic demonstration draft");
  // Simulate a concurrent host edit after generation. Applying must not overwrite it.
  await professional
    .getByLabel("Report notes", { exact: true })
    .fill("Concurrent professional report edit.");
  await professional
    .getByRole("button", {
      name: "Save report edit / increment revision",
      exact: true,
    })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Test report revised",
  );
  await discussion
    .getByRole("button", { name: "Accept into test report", exact: true })
    .click();
  await expect(professional.getByRole("alert")).toContainText(
    "Report changed during generation",
  );
  // Regenerate against the current revision using the same approved evidence.
  await professional
    .getByRole("button", {
      name: "Run Generate Factual Discussion",
      exact: true,
    })
    .click();
  await expect(
    professional
      .locator(".panel")
      .filter({
        has: professional.getByRole("heading", {
          name: "Generate factual discussion",
          exact: true,
        }),
      })
      .getByText("completed", { exact: true }),
  ).toBeVisible();
  await nav(professional, "Professional Workbench");
  const current = professional
    .locator("article.proposal")
    .filter({
      has: professional.getByRole("heading", {
        name: "radius.generate_discussion",
        exact: true,
      }),
    })
    .first();
  await current
    .getByRole("button", { name: "Accept into test report", exact: true })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Professional acceptance recorded",
  );
  await expect(current.locator(".badge").first()).toHaveText("applied");
  await professional.evaluate(() => window.scrollTo(0, 0));
  await professional.screenshot({
    path: "/tmp/fliptype-professional-result.png",
    fullPage: true,
  });
  // Manual text/region annotations use actual extracted content and persist independently from rules.
  await nav(professional, "Documents & Labels");
  const text = professional.locator(".selectable-text");
  await expect(text).toContainText("UST");
  await professional
    .getByLabel("Label definition / version", { exact: true })
    .selectOption({ label: "document.excerpt · v1" });
  await text.evaluate((element) => {
    const node = element.firstChild!;
    const start = element.textContent!.indexOf("UST");
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, start + 3);
    const selection = window.getSelection()!;
    selection.removeAllRanges();
    selection.addRange(range);
    element.dispatchEvent(new MouseEvent("mouseup", { bubbles: true }));
  });
  await expect(
    professional.getByLabel("Selected evidence", { exact: true }),
  ).toHaveValue("UST");
  await professional
    .getByRole("button", { name: "Save document annotation", exact: true })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Document-specific annotation saved",
  );
  await professional
    .getByRole("button", {
      name: "Prepare page image for region marking",
      exact: true,
    })
    .click();
  await expect(
    professional
      .locator(".panel")
      .filter({
        has: professional.getByRole("heading", {
          name: "Prepare page preview",
          exact: true,
        }),
      })
      .getByText("completed", { exact: true }),
  ).toBeVisible();
  await nav(professional, "Documents & Labels");
  const image = professional.getByRole("img", {
    name: "Prepared PDF page 1",
    exact: true,
  });
  await expect(image).toBeVisible();
  await professional
    .getByLabel("Label definition / version", { exact: true })
    .selectOption({ label: "aerial.baseline_features · v1" });
  await image.scrollIntoViewIfNeeded();
  const bounds = (await image.boundingBox())!;
  await professional.mouse.move(
    bounds.x + bounds.width * 0.2,
    bounds.y + bounds.height * 0.2,
  );
  await professional.mouse.down();
  await professional.mouse.move(
    bounds.x + bounds.width * 0.45,
    bounds.y + bounds.height * 0.35,
  );
  await professional.mouse.up();
  await professional
    .getByRole("button", { name: "Save document annotation", exact: true })
    .click();
  await expect(professional.getByRole("status")).toContainText(
    "Document-specific annotation saved",
  );
  const saved = await professional
    .locator(".region-box")
    .first()
    .getAttribute("style");
  await professional
    .getByRole("button", { name: "Zoom in", exact: true })
    .click();
  await expect(professional.locator(".region-box").first()).toHaveAttribute(
    "style",
    saved!,
  );
  await professional.reload();
  await expect(professional.locator(".region-box")).toHaveCount(1);
  await expect(professional.locator(".region-box").first()).toHaveAttribute(
    "style",
    saved!,
  );
  await admin.close();
  await professional.close();
});
