// Explicit opt-in only. Sends messages in an open sandbox conversation.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const origin = process.env.ORIGIN || "http://localhost:8000";
const mobile = { width: 390, height: 844 },
  desktop = { width: 1360, height: 884 };
const button = (page, name) => page.getByRole("button", { name, exact: true });
const message = (page) => page.getByLabel("Message", { exact: true });
async function capture(page, name) {
  assert(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  if (process.env.SCREEN_DIR)
    await page.screenshot({
      path: process.env.SCREEN_DIR + "/" + name + ".png",
    });
}
async function run(browser) {
  const ctx = await browser.newContext({ viewport: desktop });
  ctx.setDefaultTimeout(12000);
  const errors = [];
  ctx.on("page", (p) => p.on("pageerror", (e) => errors.push(e.name)));
  const ops = await ctx.newPage();
  await ops.goto(origin);
  await button(ops, "Check again").click();
  await ops.getByText("API and database connected").waitFor();
  await capture(ops, "home");
  await button(ops, "Operations").click();
  await ops.getByLabel("Desk token").fill(process.env.OPS_TOKEN);
  await ops.keyboard.press("Enter");
  const search = ops.getByRole("searchbox");
  await search.fill("zz-no-matches");
  await ops.getByText(/No matching shipments/).waitFor();
  await button(ops, "Clear filters").click();
  for (const [field, value] of Object.entries({
    language: "en",
    status: "AWAITING_DATE_SLOT",
    reason: "CUSTOMER_NOT_REACHABLE",
  }))
    await ops.getByLabel(field, { exact: true }).selectOption(value);
  await ops.locator('.rows[aria-busy="false"] .row').first().waitFor();
  const row = ops.locator(".row").first();
  await row.focus();
  await ops.keyboard.press("Enter");
  await button(ops, "Timeline").click();
  await ops.locator(".audit pre").waitFor();
  await button(ops, "Conversation").click();
  await button(ops, "Show details").click();
  const [chat] = await Promise.all([
    ctx.waitForEvent("page"),
    ops.getByRole("link", { name: /Open chat/ }).click(),
  ]);
  await chat.setViewportSize(mobile);
  await message(chat).waitFor();
  assert.equal(await chat.evaluate(() => sessionStorage.getItem("ops")), null);
  await button(ops, "Take over").click();
  await message(ops).waitFor();
  const note = "Would you like another delivery attempt?";
  await message(ops).fill(note);
  await button(ops, "Timeline").click();
  await button(ops, "Conversation").click();
  assert.equal(await message(ops).inputValue(), note);
  await message(ops).focus();
  await ops.route("**/api/ops/conversations/*", (r) =>
    r.request().method() === "POST" ? r.abort() : r.continue(),
  );
  await ops.keyboard.press("Enter");
  await ops.getByText(/Draft saved/).waitFor();
  assert.equal(await message(ops).inputValue(), note);
  await ops.unroute("**/api/ops/conversations/*");
  await button(ops, "Send").click();
  await chat.getByText(note).waitFor();
  await message(chat).fill("Yes, please");
  let posts = 0;
  await chat.route("**/api/chat/*", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    posts++;
    await new Promise((r) => setTimeout(r, 1400));
    await route.fetch();
    await route.abort();
  });
  const start = Date.now();
  await chat.keyboard.press("Enter");
  await chat.getByText("Sending…").waitFor();
  console.log("Busy feedback ms", Date.now() - start);
  await chat.keyboard.press("Enter");
  await chat.getByText(/Draft saved/).waitFor();
  assert.equal(posts, 1);
  assert.equal(await message(chat).inputValue(), "Yes, please");
  await chat.unroute("**/api/chat/*");
  await button(chat, "Send").click();
  await chat.waitForFunction(
    () => document.querySelector("input").value === "",
  );
  await ops.getByText("Yes, please", { exact: false }).waitFor();
  assert.equal(await chat.locator("article.mine").count(), 1);
  assert.equal(await chat.locator("article").count(), 3);
  await ops.setViewportSize(mobile);
  await capture(ops, "mobile-desk");
  await button(ops, "Hand back").click();
  await button(ops, "Take over").waitFor();
  await button(ops, "‹ Inbox").click();
  await button(ops, "Clear filters").click();
  await ops.locator(".row").first().waitFor();
  await button(ops, "Metrics ↓").click();
  assert(await ops.getByText("Model cost", { exact: true }).isVisible());
  await button(ops, "Less ↑").click();
  await capture(ops, "mobile-inbox");
  await message(chat).fill("Can you try tomorrow evening?");
  await chat.keyboard.press("Enter");
  await chat.locator("article").nth(4).waitFor();
  await button(chat, "Yes").click();
  assert.equal(await message(chat).inputValue(), "Yes");
  await message(chat).fill("");
  await capture(chat, "chat");
  const id = new URL(chat.url()).pathname.split("/").pop();
  await ops.setViewportSize(desktop);
  await ops
    .getByLabel("status", { exact: true })
    .selectOption("AWAITING_CONFIRM");
  await ops.locator(".row").first().click();
  await ops
    .getByText("Can you try tomorrow evening?", { exact: false })
    .waitFor();
  await button(ops, "Show details").click();
  assert(
    (
      await ops.getByRole("link", { name: /Open chat/ }).getAttribute("href")
    ).endsWith(id),
  );
  await button(ops, "Clear filters").click();
  await ops.locator('.rows[aria-busy="false"] .row').first().waitFor();
  await ops.locator(".row").filter({ hasText: "Confirming" }).first().click();
  await ops
    .getByText("Can you try tomorrow evening?", { exact: false })
    .waitFor();
  await button(ops, "Show details").click();
  assert(
    (
      await ops.getByRole("link", { name: /Open chat/ }).getAttribute("href")
    ).endsWith(id),
  );
  await capture(ops, "ops");
  await button(ops, "Timeline").click();
  await capture(ops, "timeline");
  await button(ops, "Conversation").click();
  const fresh = await ctx.newPage();
  await fresh.setViewportSize({ width: 320, height: 640 });
  await fresh.goto(origin);
  await fresh.getByText("API and database connected").waitFor();
  await capture(fresh, "mobile-home");
  await fresh.route("**/api/chat/*", (route) => route.abort(), { times: 1 });
  await fresh.getByLabel("Chat link or conversation ID").fill(chat.url());
  await fresh.keyboard.press("Enter");
  await button(fresh, "Retry").click();
  await fresh.getByText(/Can you try tomorrow evening/).waitFor();
  await capture(fresh, "narrow-chat");
  await fresh.setViewportSize(desktop);
  await capture(fresh, "desktop-chat");
  await fresh.close();
  if (process.env.CONFIRM_SANDBOX === "yes") {
    await button(ops, "Timeline").click();
    assert.equal(await ops.locator('[data-role="operation"]').count(), 0);
    await button(chat, "Yes").click();
    await button(chat, "Send").click();
    await ops.locator(".meta .RESOLVED").waitFor({ timeout: 60000 });
    assert.equal(await ops.locator('[data-role="operation"]').count(), 1);
    assert.equal(await ops.locator('[data-role="confirmation"]').count(), 1);
    assert.match(
      await ops.locator('[data-role="result"]').innerText(),
      /confirmed/,
    );
    assert.match(
      await ops
        .locator('[data-role="tms"]')
        .allInnerTexts()
        .then((lines) => lines.join(" ")),
      /Response · HTTP 2/,
    );
    await capture(ops, "confirmed");
    await button(ops, "Conversation").click();
    await capture(chat, "booked");
    console.log("PASS one confirmed re-attempt with sandbox HTTP success");
  }
  assert.deepEqual(errors, []);
  console.log(
    "PASS desktop/mobile, keyboard, takeover/release, dropped desk send, delayed lost customer response, retry, link, timeline, confirming",
  );
  if (process.env.KEEP_OPEN) {
    await ops.bringToFront();
    await new Promise((resolve) => browser.on("disconnected", resolve));
  }
}
async function main() {
  assert(process.env.TEST_SANDBOX === "yes" && process.env.OPS_TOKEN);
  const browser = await chromium.launch({
    channel: "chrome",
    headless: !process.env.KEEP_OPEN,
  });
  try {
    await run(browser);
  } finally {
    await browser.close();
  }
}
main().catch((e) => {
  console.error(
    e.message.replace(/[a-f0-9-]{32,}/gi, "[private]").slice(0, 400),
    e.stack
      .split("\n")
      .filter((l) => l.includes("browser.cjs"))
      .join("\n"),
  );
  process.exitCode = 1;
});
