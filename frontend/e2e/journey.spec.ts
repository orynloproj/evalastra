import { expect, test } from "@playwright/test";

test("login, isolate teams, register an agent, run a case, and open the report", async ({ page }) => {
  const stamp = Date.now();
  const agentName = `Journey agent ${stamp}`;
  const suiteName = `Journey suite ${stamp}`;
  const hitlName = `Journey HITL ${stamp}`;
  await page.goto("/login");
  await page.getByLabel("Email").fill("alice@demo.evalastra");
  await page.getByLabel("Password").fill("DemoPass123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  const switcher = page.getByLabel("Team switcher");
  await switcher.selectOption({ label: "Risk · viewer" });
  await page.getByRole("link", { name: "Agents" }).click();
  await expect(page.getByText("Support QA")).toHaveCount(0);

  await switcher.selectOption({ label: "Support · team admin" });
  await page.getByRole("link", { name: "Register agent" }).click();
  await page.getByLabel("Name").fill(agentName);
  await page.getByRole("button", { name: "Next" }).click();
  await page.getByLabel("Endpoint URL").fill("http://mock-agent:8090/v1/qa");
  for (let step = 0; step < 4; step += 1) {
    await page.getByRole("button", { name: "Next" }).click();
  }
  await page.getByRole("button", { name: "Save draft endpoint" }).click();
  await expect(page.getByRole("button", { name: "Saved" })).toBeVisible();
  await page.getByRole("button", { name: "Confirm and test connection" }).click();
  await expect(page.getByText(/validated/i)).toBeVisible();

  await page.getByRole("link", { name: "Test Suites" }).click();
  await page.getByPlaceholder("Suite name").fill(suiteName);
  await page.getByRole("button", { name: "Create suite" }).click();
  await page.getByRole("button", { name: suiteName }).click();
  await page.getByRole("button", { name: "Save cases" }).click();
  await expect(page.locator("[data-sonner-toast]").filter({ hasText: "Cases saved" })).toBeVisible();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.locator("[data-sonner-toast]").filter({ hasText: "Published" })).toBeVisible();

  await page.getByRole("link", { name: "Evaluations" }).click();
  await page.getByRole("link", { name: "Launch evaluation" }).click();
  await page.getByLabel("Name").fill("Journey run");
  await page.getByLabel("Agent version").selectOption({ label: `${agentName} 1.0.0` });
  await page.getByLabel("Dataset version").selectOption({ label: suiteName });
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByText("Overall success")).toBeVisible({ timeout: 30_000 });

  await page.getByRole("link", { name: "Test Suites" }).click();
  await page.getByPlaceholder("Suite name").fill(hitlName);
  await page.getByRole("button", { name: "Create suite" }).click();
  await page.getByRole("button", { name: hitlName }).click();
  await page.getByLabel("Case content").fill(
    JSON.stringify([
      {
        name: "Manual refund",
        case_type: "hitl",
        input: "Please refund $40",
        expected: "Refund of 40.0 approved",
        hitl_spec: {
          mode: "manual",
          expected_action: "approve_refund",
          expected_payload: { amount: 40, currency: "USD" },
          expected_resume_behavior: "completed",
          expected_final_outcome: "refund_approved",
          expected_final_text: "Refund of 40.0 approved",
        },
        turns: [{ turn_index: 0, turn_key: "ask", user_message: "Please refund $40", expected_response: "Refund of 40.0 approved" }],
      },
    ]),
  );
  await page.getByRole("button", { name: "Save cases" }).click();
  await expect(page.locator("[data-sonner-toast]").filter({ hasText: "Cases saved" })).toBeVisible();
  await page.getByRole("button", { name: "Publish", exact: true }).click();
  await expect(page.locator("[data-sonner-toast]").filter({ hasText: "Published" })).toBeVisible();
  await page.getByRole("link", { name: "Evaluations" }).click();
  await page.getByRole("link", { name: "Launch evaluation" }).click();
  await page.getByLabel("Name").fill("Journey HITL run");
  await page.getByLabel("Agent version").selectOption({ label: "Refund Desk 1.0.0" });
  await page.getByLabel("Dataset version").selectOption({ label: hitlName });
  await page.getByRole("button", { name: "Run evaluation" }).click();
  await expect(page.getByText("waiting for human")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "HITL Review" }).click();
  await expect(page.getByRole("heading", { name: "HITL review" })).toBeVisible();
  const approve = page.getByRole("button", { name: "Approve" }).first();
  await expect(approve).toBeVisible();
  await approve.click();
  await expect(page.locator("[data-sonner-toast]").filter({ hasText: "Decision recorded" })).toBeVisible();
});

test("switching teams does not reuse the previous team's agents", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("alice@demo.evalastra");
  await page.getByLabel("Password").fill("DemoPass123!");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Team switcher").selectOption({ label: "Support · team admin" });
  await page.getByRole("link", { name: "Agents" }).click();
  await expect(page.getByText("Support QA")).toBeVisible();
  await page.getByLabel("Team switcher").selectOption({ label: "Risk · viewer" });
  await expect(page.getByText("Support QA")).toHaveCount(0);
});
