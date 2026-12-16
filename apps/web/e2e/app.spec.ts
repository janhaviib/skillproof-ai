import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";

const RESUME = fileURLToPath(new URL("./fixtures/resume.txt", import.meta.url));

test("landing page leads to the resume flow without a GitHub account", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Prove it/ })).toBeVisible();
  await page.getByRole("link", { name: "Start with your resume" }).click();
  await expect(page).toHaveURL(/\/app\/resume$/);
  await expect(page.getByRole("heading", { name: /checked against real jobs/ })).toBeVisible();
});

test("GitHub-only pages explain both ways in", async ({ page }) => {
  await page.goto("/app/matches");
  await expect(page.getByRole("heading", { name: "Link your GitHub" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Or upload a resume" })).toBeVisible();
});

test("search works without signing in", async ({ page }) => {
  await page.goto("/app/search");
  await page.getByRole("textbox", { name: "Search jobs" }).fill("python fastapi");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText("Backend Engineer Intern").first()).toBeVisible();
});

test("resume → matches → fit → draft → tracker", async ({ page }) => {
  await page.goto("/app/resume");
  await page.getByTestId("resume-input").setInputFiles(RESUME);

  // What the resume shows, with specific checks.
  await expect(page.getByText("Used in your bullets")).toBeVisible();
  await expect(page.getByTitle(/FastAPI and PostgreSQL serving/).first()).toBeVisible();
  await expect(page.getByText("Measurable results.")).toBeVisible();

  // Matches, then the fit for one job with concrete fixes.
  await page.getByRole("button", { name: /Backend Engineer Intern/ }).first().click();
  await expect(page.getByText("Resume fit for this job")).toBeVisible();
  await expect(page.getByText(/\d+%/).first()).toBeVisible();
  await expect(page.getByText("Show it").first()).toBeVisible(); // Kubernetes is only listed
  await page.getByRole("link", { name: "Draft an email about this role" }).click();

  // Contacts: the address the company published in the post comes first, labelled.
  await expect(page).toHaveURL(/\/app\/outreach\/new\?job=/);
  const careers = page.getByRole("radio", { name: /careers@acme\.dev/ });
  await expect(careers).toContainText("Published in the job post");
  await careers.click();

  // Draft grounded in proof, with a verdict from the decision layer.
  await page.getByLabel("Your name (as you sign emails)").fill("Asha Rao");
  await page.getByRole("button", { name: "Write a draft" }).click();
  await expect(page.getByText("Verdict:")).toBeVisible();
  const body = page.getByLabel(/^Body/);
  await expect(body).toHaveValue(/Backend Engineer Intern/);
  await expect(body).toHaveValue(/from my resume/);
  const gmail = page.getByRole("link", { name: "Open in Gmail" });
  await expect(gmail).toHaveAttribute("aria-disabled", "false");
  await expect(gmail).toHaveAttribute("href", /mail\.google\.com.*to=careers%40acme\.dev/);

  // Spam and placeholders block sending until fixed.
  const original = await body.inputValue();
  await body.fill(`${original}\n\nURGENT!!! Click here [Your Name]`);
  await expect(page.getByText("No spam phrases")).toBeVisible();
  await expect(gmail).toHaveAttribute("aria-disabled", "true");
  await body.fill(original);
  await expect(gmail).toHaveAttribute("aria-disabled", "false");

  // Claims the resume doesn't back are named, and block sending too.
  await body.fill(original.replace("\n\n", "\n\nI'm a senior engineer with 9 years of Rust.\n\n"));
  await expect(page.getByText(/Not in your resume or code: senior, Rust, 9 years/)).toBeVisible();
  await expect(gmail).toHaveAttribute("aria-disabled", "true");
  await body.fill(original);
  await expect(gmail).toHaveAttribute("aria-disabled", "false");

  // Save, then track it.
  await page.getByRole("button", { name: "Save to tracker" }).click();
  await expect(page).toHaveURL(/\/app\/outreach$/);
  const markSent = page.getByRole("button", { name: "Mark sent" });
  await expect(markSent).toBeVisible();
  await expect(page.getByText("careers@acme.dev").first()).toBeVisible();
  await markSent.click();
  await expect(page.getByRole("button", { name: "Got a reply" })).toBeVisible();
  await expect(page.getByText("1/15")).toBeVisible();
});

test("the do-not-contact list blocks a draft", async ({ page }) => {
  await page.goto("/app/outreach");
  await page.evaluate(() => {
    const item = {
      id: "x1",
      jobId: "00000000-0000-0000-0000-000000000000",
      jobTitle: "Platform Engineer Intern",
      company: "Acme Robotics",
      contact: { name: "Ada", email: "ada@acme.dev", role: "leadership", source: "pattern" },
      subject: "Platform intern",
      body: "Hi Ada",
      status: "draft",
      createdAt: new Date().toISOString(),
    };
    localStorage.setItem("sp-outreach", JSON.stringify([item]));
  });
  await page.reload();
  await expect(page.getByRole("link", { name: "Open in Gmail" })).toBeVisible();
  await page.getByLabel("Do-not-contact list").fill("acme.dev");
  await page.getByRole("button", { name: "Save list" }).click();
  await expect(page.getByText("This address is on your do-not-contact list.")).toBeVisible();
  await expect(page.getByRole("link", { name: "Open in Gmail" })).toHaveCount(0);
});
