// The demo walkthrough on a running service, in a private browser window.
//   URL=https://HOST TOKEN=<agent token> node tests/walkthrough.cjs
// It uses one waiting English case of the service's own sandbox tenant and books one
// re-attempt there. No customer, messaging channel or parcel is involved.
// SCREEN_DIR saves screenshots. INSECURE=1 accepts a local rehearsal certificate.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const { URL: origin, TOKEN: token, SCREEN_DIR: dir } = process.env;
const button = (page, name) => page.getByRole("button", { name, exact: true });
const step = (text) => console.log("PASS", text);

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  const problems = [];
  const open = async (width, height) => {
    // A new context has no cookies, storage or sign-in, like an incognito window.
    const context = await browser.newContext({
      viewport: { width, height },
      ignoreHTTPSErrors: process.env.INSECURE === "1",
    });
    context.setDefaultTimeout(45000);
    const page = await context.newPage();
    page.on("pageerror", (e) => problems.push(e.message));
    return page;
  };
  const shot = (page, name) =>
    dir ? page.screenshot({ path: `${dir}/${name}.png` }) : null;
  try {
    const ops = await open(1360, 884);
    await ops.goto(origin);
    await ops.getByRole("heading", { name: "NDR Rescue" }).waitFor();
    await ops.getByText("API and database connected").waitFor();
    await shot(ops, "walk-1-home");
    step("1 home page explains the service without signing in");

    await button(ops, "Operations").click();
    await ops.getByLabel("Desk token").fill("not-a-token");
    await ops.keyboard.press("Enter");
    await ops.getByRole("alert").waitFor();
    await ops.getByLabel("Desk token").fill(token);
    await ops.keyboard.press("Enter");
    await ops.locator(".row").first().waitFor();
    step("2 desk refuses a wrong token and opens with the right one");

    const api = async (path) => {
      const r = await ops.request.get(origin + "/api/ops/" + path, {
        headers: { Authorization: "Bearer " + token },
      });
      assert.equal(r.status(), 200);
      return r.json();
    };
    const waiting = await api(
      "conversations?status=AWAITING_DATE_SLOT&language=en",
    );
    const item = waiting.items[0];
    assert(item, "no English case is waiting for a date yet");
    await ops.getByRole("searchbox").fill(item.awb);
    await ops.waitForFunction(
      () => document.querySelectorAll(".row").length === 1,
    );
    await ops.locator(".row").click();
    await ops.locator(".thread article").first().waitFor();
    const link = ops.getByRole("link", { name: /Pilot inbox/ });
    const inbox = await open(390, 844);
    await inbox.goto(origin + (await link.getAttribute("href")));
    await inbox.getByRole("link", { name: /Open customer chat/ }).click();
    const chat = inbox;
    await chat.locator("article").first().waitFor();
    step("3 customer reaches the chat from the simulated inbox");

    const days = chat.locator(".choices .suggestions").first();
    await days.getByRole("button").nth(1).click();
    await button(chat, "evening").click();
    const wanted = await chat.getByRole("textbox").inputValue();
    await button(chat, "Send").click();
    await button(chat, "Yes").waitFor();
    const operations = async () =>
      (await api("conversations/" + item.id)).events.filter(
        (e) => e.role === "operation",
      ).length;
    assert.equal(await operations(), 0);
    await shot(chat, "walk-2-confirm");
    await button(chat, "Yes").click();
    await button(chat, "Send").click();
    await chat.locator(".state-line").filter({ hasText: "accepted" }).waitFor();
    assert.equal(await operations(), 1);
    step("4 nothing is sent before Yes, then the TMS accepts one booking");

    await chat.getByRole("textbox").fill("This is wrong, I wanted the morning");
    await button(chat, "Send").click();
    await button(ops, "Timeline").click();
    const agreed = ops.getByRole("region", { name: "What was agreed" });
    await agreed.getByText(/The customer wrote 1 more message/).waitFor();
    const text = await agreed.innerText();
    assert(text.includes("evening") && text.includes(wanted.slice(0, 10)));
    assert.match(text, /confirmed/);
    await shot(ops, "walk-3-agreed");
    step("5 timeline shows who asked for the evening and the TMS answer");

    await button(ops, "Take over").click();
    await button(ops, "Hand back").waitFor();
    await button(ops, "Conversation").click();
    await ops
      .getByLabel("Message", { exact: true })
      .fill("Sorry about that. I will correct the time with the courier team.");
    await button(ops, "Send").click();
    await chat.getByText("I will correct the time").waitFor();
    await button(ops, "Hand back").click();
    await ops.getByText(/Handed back/).waitFor();
    assert.equal(await operations(), 1);
    step("6 operator takes over, replies and hands back, still one booking");

    await button(ops, "Queue").click();
    await ops.getByRole("heading", { name: "TMS requests" }).waitFor();
    await button(ops, "Metrics").click();
    await ops
      .getByText(/not yet known|unknown/i)
      .first()
      .waitFor();
    await shot(ops, "walk-4-queue");
    step("7 queue and pilot measures open, unknown results stay unknown");
    assert.deepEqual(problems, []);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error("FAIL", e.message);
  process.exit(1);
});
