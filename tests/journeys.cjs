// Browser journeys on the real app. Start tests/browser_server.py first and pass its
// JSON line in SERVER. Mock mode uses a TMS double. Sandbox mode writes to a fresh
// disposable tenant. No real customer, messaging channel or phone is involved.
const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const axe = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const server = JSON.parse(process.env.SERVER);
const mock = server.mode === "mock";
const sizes = {
  desktop: { width: 1360, height: 884 },
  phone: { width: 390, height: 844 },
  small: { width: 320, height: 640 },
};
// Tomorrow, or Monday when tomorrow is a Sunday, which the assistant refuses.
const saturday =
  new Date().toLocaleDateString("en", {
    timeZone: "Asia/Kolkata",
    weekday: "long",
  }) === "Saturday";
const soon = saturday ? "day after tomorrow evening" : "tomorrow evening";
const words = {
  en: ["Message", "Send", "Yes", "evening", "Suggested replies", "en-IN"],
  hinglish: [
    "Message",
    "Bhejein",
    "Haan",
    "shaam",
    "Jawab ke options",
    "hi-Latn",
  ],
  hi: ["संदेश", "भेजें", "हाँ", "शाम", "सुझाए गए जवाब", "hi-IN"],
  ta: ["செய்தி", "அனுப்பு", "ஆம்", "மாலை", "பரிந்துரைக்கப்பட்ட பதில்கள்", "ta-IN"],
};
const starters = {
  "payment-mode": {
    en: "I want to pay online",
    hinglish: "Online payment karna hai",
    hi: "ऑनलाइन भुगतान करना है",
    ta: "ஆன்லைனில் பணம் செலுத்த வேண்டும்",
  },
  rto: {
    en: "I don't want this order",
    hinglish: "Order nahi chahiye",
    hi: "ऑर्डर नहीं चाहिए",
    ta: "இந்த ஆர்டர் வேண்டாம்",
  },
  address: {
    en: "Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038",
    hinglish: "Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, 560038",
    hi: "Flat 302, Shanti Apartments, Sector 21, SBI ATM के पास, 560038",
    ta: "Flat 302, Shanti Apartments, Sector 21, SBI ATM அருகில், 560038",
  },
};
const done = /accepted|maan li|स्वीकार|ஏற்றுக்கொண்டது/;
const noted = /not confirmed it yet/;
const passed = [];
const failed = [];
let browser;

const exact = (page, name) => page.getByRole("button", { name, exact: true });
// The desk shows only the end of an AWB, so find a case by the desk's own reference.
const line = (page, name) =>
  page.locator(`.row[data-ref="${server.cases[name].ref}"]`);
const hidden = ({ awb }) =>
  "••••" + awb.slice(awb.length - Math.min(4, Math.floor(awb.length / 3)));
async function control(body = {}) {
  const r = await fetch(server.origin + "/__test__", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}
async function writes(name) {
  const all = (await control()).writes;
  return all.filter(([awb]) => awb === server.cases[name].awb);
}
async function timeline(name) {
  const r = await fetch(
    server.origin + "/api/ops/conversations/" + server.cases[name].id,
    { headers: { Authorization: "Bearer " + server.tokens.lead } },
  );
  return r.json();
}
async function scan(page, name) {
  const found = await page.evaluate(async (source) => {
    if (!window.axe) new Function(source).call(window);
    const result = await window.axe.run(document, {
      runOnly: ["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa", "best-practice"],
    });
    return result.violations.map(
      (v) =>
        `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target).join(", ")}`,
    );
  }, axe);
  assert.deepEqual(found, [], name);
  const wide = await page.evaluate(
    () => document.documentElement.scrollWidth - innerWidth,
  );
  assert(wide <= 0, `${name} overflows by ${wide}px`);
  scan.count = (scan.count ?? 0) + 1;
  if (process.env.SCREEN_DIR)
    await page.screenshot({ path: `${process.env.SCREEN_DIR}/${name}.png` });
}
async function open(size = "phone") {
  const context = await browser.newContext({ viewport: sizes[size] });
  context.setDefaultTimeout(mock ? 12000 : 45000);
  const page = await context.newPage();
  page.problems = [];
  page.on("pageerror", (e) => page.problems.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource/.test(m.text()))
      page.problems.push(m.text());
  });
  return page;
}
async function customer(name, size) {
  const page = await open(size);
  await page.goto(server.origin + "/chat/" + server.cases[name].id);
  await page.locator("article").first().waitFor();
  return page;
}
async function desk(role = "lead", size = "desktop") {
  const page = await open(size);
  await page.goto(server.origin + "/ops");
  await page.getByLabel("Desk token").fill(server.tokens[role]);
  await page.keyboard.press("Enter");
  await page.locator(".row").first().waitFor();
  return page;
}
async function find(page, name) {
  const awb = server.cases[name].awb;
  await page.getByRole("searchbox").fill(awb);
  const row = line(page, name);
  await row.waitFor();
  await page.waitForFunction(
    () => document.querySelectorAll(".row").length === 1,
  );
  await row.click();
  await page.locator(".thread article").first().waitFor();
}
// The newest assistant reply after an action, once the screen has settled.
async function say(page, text, lang = "en") {
  const box = page.getByRole("textbox");
  if (text !== null) await box.fill(text);
  await exact(page, words[lang][1]).click();
  await page.waitForFunction(
    () => !document.querySelector("form input")?.value,
  );
}
async function pickSlot(page, lang, day = 1) {
  const days = page
    .locator(".choices .suggestions")
    .first()
    .getByRole("button");
  const label = await days.nth(day).innerText();
  await days.nth(day).click();
  await exact(page, words[lang][3]).click();
  const text = await page.getByRole("textbox").inputValue();
  const { options } = await page.evaluate(async () =>
    (await fetch("/api" + location.pathname)).json(),
  );
  // People read a named day. The TMS still gets the exact date.
  assert.equal(text, `${options[day].text} ${words[lang][3]}`);
  return { date: options[day].date, label };
}
async function agree(page, lang) {
  await exact(page, words[lang][2]).click();
  assert.equal(await page.getByRole("textbox").inputValue(), words[lang][2]);
  await say(page, null, lang);
}
async function close(page) {
  assert.deepEqual(page.problems, []);
  await page.context().close();
}

async function journey(lang, action, size) {
  const name = `${lang}/${action}`;
  const page = await customer(name, size);
  const [message, , , , , tag] = words[lang];
  assert.equal(await page.evaluate(() => document.documentElement.lang), tag);
  await page.getByRole("textbox", { name: message }).waitFor();
  if (size !== "small") assert(await page.locator(".welcome").isVisible());
  let date;
  if (action === "reattempt") {
    ({ date } = await pickSlot(page, lang));
    await say(page, null, lang);
  } else if (action === "address") {
    assert(await page.locator("#hint").isVisible());
    await say(page, starters.address[lang], lang);
  } else if (action === "opt-out") {
    await say(page, "STOP", lang);
    await page.locator(".state-line").waitFor();
    assert.equal(await page.getByRole("textbox").count(), 0);
    assert.equal(await page.locator(".choices").count(), 0);
  } else {
    await exact(page, starters[action][lang]).click();
    await say(page, null, lang);
  }
  if (action !== "opt-out") {
    const yes = exact(page, words[lang][2]);
    await yes.waitFor();
    if (action === "reattempt") {
      const shown = await page.locator(".proposal strong").innerText();
      const day = String(Number(date.slice(8)));
      assert(shown.includes(day) && shown.includes(words[lang][3]), shown);
      assert(shown.endsWith("(IST)"), shown);
      const asked = await page.locator("article").last().innerText();
      assert(!/\d{4}-\d\d/.test(asked) && asked.includes(` ${day} `), asked);
    }
    if (action === "address") {
      const card = page.locator(".proposal strong");
      assert.match(await card.first().innerText(), /^Flat 302, .*SBI ATM$/);
      assert.match(await card.last().innerText(), / 560038$/);
    }
    const before = await timeline(name);
    assert(
      !before.events.some((e) => e.role === "operation"),
      "write before consent",
    );
    if (mock) assert.equal((await writes(name)).length, 0);
    await agree(page, lang);
    await page.locator(".state-line").filter({ hasText: done }).waitFor();
  }
  const after = await timeline(name);
  assert.equal(after.events.filter((e) => e.role === "operation").length, 1);
  if (action === "opt-out") {
    assert.equal(after.status, "OPTED_OUT");
  } else {
    assert.equal(after.status, "RESOLVED");
    assert.equal(
      after.events.filter((e) => e.role === "confirmation").length,
      1,
    );
  }
  assert.equal(after.delivered, null, "nothing here proves a delivery");
  if (mock) {
    const sent = await writes(name);
    assert.deepEqual(
      sent.map((w) => w[1]),
      [action],
    );
    if (date) assert.equal(JSON.parse(sent[0][2]).date, date);
  }
  await close(page);
}

async function language() {
  // No stored preference: the greeting comes in two languages, then the customer picks.
  let page = await customer("greeting");
  assert.match(
    await page.locator("article").first().innerText(),
    /[\u0900-\u097f]/,
  );
  await page.getByLabel("Language").selectOption("ta");
  await page
    .locator("article")
    .nth(1)
    .filter({ hasText: /[\u0b80-\u0bff]/ })
    .waitFor();
  assert.equal(
    await page.evaluate(() => document.documentElement.lang),
    "ta-IN",
  );
  assert.equal(await page.locator("article[lang=ta]").count(), 1);
  assert.equal(
    (await timeline("greeting")).replied_at,
    null,
    "choosing is no reply",
  );
  await page.reload();
  await page.getByRole("textbox", { name: "செய்தி" }).waitFor();
  await close(page);
  // Switching at the confirmation repeats the same proposal and changes nothing.
  page = await customer("switch");
  const { date } = await pickSlot(page, "en");
  await say(page, null);
  await exact(page, "Yes").waitFor();
  await page.getByLabel("Language").selectOption("hi");
  await exact(page, "हाँ").waitFor();
  const repeated = await page.locator("article").last().innerText();
  assert(repeated.includes(` ${Number(date.slice(8))} `), repeated);
  assert.match(repeated, /वार \d+ \S+ · /);
  assert.equal((await writes("switch")).length, 0);
  await agree(page, "hi");
  await page.locator(".state-line").filter({ hasText: done }).waitFor();
  assert.equal(JSON.parse((await writes("switch"))[0][2]).date, date);
  await close(page);
}

async function correction() {
  const page = await customer("correct");
  await pickSlot(page, "en", 1);
  await say(page, null);
  await exact(page, "Change day or time").click();
  await scan(page, "chat-correcting");
  // Late on some evenings only two days are open, so change to the other one.
  const { date } = await pickSlot(page, "en", 0);
  await say(page, null);
  await page.waitForFunction(
    () => document.querySelectorAll("article").length === 5,
  );
  assert.equal((await writes("correct")).length, 0);
  // "No" must not book, return or close anything.
  await exact(page, "No").click();
  await say(page, null);
  await exact(page, "New delivery time").waitFor();
  assert.equal((await writes("correct")).length, 0);
  await exact(page, "New delivery time").click();
  const last = await pickSlot(page, "en", 0);
  assert.equal(last.date, date);
  await say(page, null);
  await exact(page, "Yes").waitFor();
  await agree(page, "en");
  await page.locator(".state-line").filter({ hasText: done }).waitFor();
  const sent = await writes("correct");
  assert.equal(sent.length, 1);
  assert.equal(JSON.parse(sent[0][2]).date, date);
  await close(page);
}

async function connection() {
  const page = await open();
  const url = server.origin + "/chat/" + server.cases["offline-chat"].id;
  await page.route("**/api/chat/*", (r) => r.abort(), { times: 1 });
  await page.goto(url);
  await exact(page, "Retry").click();
  await page.locator("article").first().waitFor();
  // The request never leaves the phone. The text stays, and one tap sends it.
  await pickSlot(page, "en");
  const kept = await page.getByRole("textbox").inputValue();
  await page.route("**/api/chat/*", (r) =>
    r.request().method() === "POST" ? r.abort() : r.continue(),
  );
  await exact(page, "Send").click();
  await page.getByText(/Draft saved/).waitFor();
  assert.equal(await page.getByRole("textbox").inputValue(), kept);
  await scan(page, "chat-send-failed");
  await page.unroute("**/api/chat/*");
  // The server answers but the phone never hears it. A retry must not repeat it.
  let posts = 0;
  // Reading fails too, so the screen cannot see that the message arrived.
  await page.route("**/api/chat/*", async (route) => {
    if (route.request().method() !== "POST") return route.abort();
    posts++;
    await new Promise((resolve) => setTimeout(resolve, 600));
    const answer = await route.fetch();
    if (posts === 1) await route.abort();
    else await route.fulfill({ response: answer });
  });
  await page.keyboard.press("Enter");
  await page.getByText("Sending…").waitFor();
  await page.keyboard.press("Enter");
  await page.getByText(/Draft saved/).waitFor();
  assert.equal(posts, 1);
  assert.equal(await exact(page, "Try now").count(), 0, "one way to go on");
  await exact(page, "Send").click();
  await exact(page, "Yes").waitFor();
  assert.equal(posts, 2);
  await page.unroute("**/api/chat/*");
  assert.equal(await page.locator("article.mine").count(), 1);
  // Losing the connection while reading.
  await page.route("**/api/chat/*", (r) => r.abort());
  await page.getByText("Connection lost. Trying again.").waitFor();
  await page.unroute("**/api/chat/*");
  await exact(page, "Try now").click();
  await page
    .getByText("Connection lost. Trying again.")
    .waitFor({ state: "detached" });
  await page.goto(server.origin + "/chat/00000000-0000-4000-8000-000000000000");
  await page
    .getByRole("heading", { name: "We cannot open this chat" })
    .waitFor();
  await page.getByRole("link", { name: "Enter another link" }).waitFor();
  await close(page);
}

async function drafts() {
  const page = await customer("draft");
  const box = page.getByRole("textbox");
  const mine = page.locator("article.mine");
  const stored = () => page.evaluate(() => Object.keys(sessionStorage).length);
  // Unsent text survives a refresh, in this tab only.
  await box.fill("Please call before you come");
  await page.reload();
  await box.waitFor();
  assert.equal(await box.inputValue(), "Please call before you come");
  const other = await page.context().newPage();
  await other.goto(page.url());
  await other.getByRole("textbox").waitFor();
  assert.equal(await other.getByRole("textbox").inputValue(), "");
  await other.close();
  await box.fill("");

  // The message arrives and the answer is lost. The chat shows it, so the box
  // empties by itself instead of asking for it again.
  await pickSlot(page, "en");
  const lost = async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    await route.fetch();
    await route.abort();
  };
  await page.route("**/api/chat/*", lost);
  await exact(page, "Send").click();
  await mine.waitFor();
  await exact(page, "Yes").waitFor();
  assert.equal(await box.inputValue(), "");
  assert.equal(await page.getByText(/Draft saved/).count(), 0);
  assert.equal(await stored(), 0, "a sent message is not kept");
  await page.unroute("**/api/chat/*");

  // Refreshed while the answer was on its way: still one message.
  let posted;
  const reached = new Promise((resolve) => (posted = resolve));
  await page.route("**/api/chat/*", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    await route.fetch();
    posted();
  });
  await exact(page, "No").click();
  await exact(page, "Send").click();
  await reached;
  await page.unroute("**/api/chat/*");
  await page.reload();
  await mine.nth(1).waitFor();
  await page.waitForFunction(
    () => document.querySelector("form input").value === "",
  );
  assert.equal(await mine.count(), 2);

  // The same text as an older message is a new message, not an answered one.
  await box.fill("No");
  await page.reload();
  await mine.nth(1).waitFor();
  assert.equal(await box.inputValue(), "No");

  // Opting out clears whatever was typed.
  await box.fill("STOP");
  await page.keyboard.press("Enter");
  await box.waitFor({ state: "detached" });
  assert.equal(await stored(), 0);
  await close(page);
}

async function broken() {
  // The page's own script never arrives.
  const page = await open();
  const url = server.origin + "/chat/" + server.cases.narrow.id;
  await page.route("**/assets/*.js", (r) => r.abort());
  await page.goto(url);
  assert(!(await page.getByText(/taking too long/).isVisible()));
  await page.getByText(/taking too long/).waitFor();
  await scan(page, "page-not-started");
  await page.unroute("**/assets/*.js");
  await page.getByRole("link", { name: "Reload" }).click();
  await page.locator("article").first().waitFor();
  // The screen fails while it is open.
  await page.route("**/api/chat/*", (r) =>
    r.fulfill({ json: { status: "AWAITING_INTENT", language: "hi" } }),
  );
  await page.getByText(/This page stopped working/).waitFor();
  await scan(page, "page-crashed");
  assert(page.problems.length, "the failure is still reported");
  page.problems.length = 0;
  await page.unroute("**/api/chat/*");
  await page.keyboard.press("Enter");
  await page.locator("article").first().waitFor();
  await close(page);
}

async function indiaTime() {
  // A phone set to New York shows the same times as one in India.
  const read = async (timezoneId) => {
    const context = await browser.newContext({ timezoneId });
    const page = await context.newPage();
    await page.goto(server.origin + "/chat/" + server.cases.narrow.id);
    const first = page.locator("article").first();
    await first.waitFor();
    const at = await first.locator("time").getAttribute("datetime");
    const shown = await first.locator("time").innerText();
    const day = await page.locator(".day").first().innerText();
    await context.close();
    return { at, shown, day };
  };
  const [home, away] = await Promise.all(
    ["Asia/Kolkata", "America/New_York"].map(read),
  );
  assert.deepEqual(home, away);
  assert(home.day.endsWith(" · IST"));
  const [hour, minute] = new Date(Date.parse(home.at) + 5.5 * 3600e3)
    .toISOString()
    .slice(11, 16)
    .split(":");
  const clock = `${String(hour % 12 || 12).padStart(2, "0")}:${minute}`;
  assert(home.shown.startsWith(clock), `${home.shown} is not ${clock}`);
}

async function addressCard() {
  const page = await customer("address", "small");
  const card = page.locator(".proposal");
  // Most people give no landmark. Their own city replaces the old one.
  await say(page, "Flat 4B, Sunrise Apartments, Andheri West, Mumbai 400058");
  await card.getByText("Mumbai 400058", { exact: true }).waitFor();
  await say(page, "Flat 302, Lake Road, near SBI ATM, 560038");
  await card.getByText("Lake Road").waitFor();
  const [, street, area] = (await card.innerText()).split("\n");
  assert.equal(street, "Flat 302, Lake Road, SBI ATM");
  assert.match(area, / 560038$/);
  await scan(page, "chat-address-card");
  // A second tab changes the address while this one cannot hear about it.
  await page.route("**/api/chat/*", (r) =>
    r.request().method() === "GET" ? r.abort() : r.continue(),
  );
  const other = await page.context().newPage();
  await other.goto(page.url());
  await exact(other, "My address is wrong").click();
  await say(other, null);
  await say(other, "House 9, Park Street, near Old Temple, 560001");
  await other.locator(".proposal").getByText("Park Street").waitFor();
  // This tab still shows Lake Road, so its yes must not approve Park Street.
  await card.getByText("Lake Road").waitFor();
  await exact(page, "Yes").click();
  await exact(page, "Send").click();
  await card.getByText("Park Street").waitFor();
  assert.equal(await card.getByText("Lake Road").count(), 0);
  if (mock) assert.equal((await writes("address")).length, 0);
  await page.unroute("**/api/chat/*");
  await agree(page, "en");
  await page.locator(".state-line").filter({ hasText: done }).waitFor();
  assert.equal(await card.count(), 0);
  if (mock) {
    const [[, , body], ...more] = await writes("address");
    assert.equal(JSON.parse(body).line1, "House 9, Park Street");
    assert.equal(more.length, 0);
  }
  await other.close();
  await close(page);
}

async function expiredSlot() {
  const page = await customer("expired", "small");
  await pickSlot(page, "en", 0);
  await say(page, null);
  await exact(page, "Yes").waitFor();
  // The offered day passes while the customer is still deciding.
  await page.route("**/api/chat/*", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const response = await route.fetch();
    const json = await response.json();
    json.options.shift();
    await route.fulfill({ response, json });
  });
  await page.getByText("This time is no longer available").waitFor();
  assert.equal(await exact(page, "Yes").count(), 0);
  await page.getByText("Choose a day · IST").waitFor();
  await scan(page, "chat-expired-slot");
  if (mock) assert.equal((await writes("expired")).length, 0);
  await close(page);
}

async function book(name) {
  const page = await customer(name);
  const { date } = await pickSlot(page, "en");
  await say(page, null);
  await exact(page, "Yes").waitFor();
  return { page, date };
}
async function lostResponse() {
  const { page, date } = await book("lost");
  await control({ faults: ["lost"] });
  await agree(page, "en");
  await page.locator(".state-line").filter({ hasText: done }).waitFor();
  const sent = await writes("lost");
  assert.equal(sent.length, 1);
  assert.equal(JSON.parse(sent[0][2]).date, date);
  await close(page);
}
async function outage() {
  const { page } = await book("outage");
  const ops = await desk();
  await control({ offline: true });
  try {
    await agree(page, "en");
    await page.locator(".state-line").filter({ hasText: noted }).waitFor();
    assert(!done.test(await page.locator(".state-line").innerText()));
    await scan(page, "chat-noted");
    await find(ops, "outage");
    const facts = ops.locator(".facts");
    await facts.getByText("Book re-attempt · Uncertain").waitFor();
    await facts.locator("summary").click();
    await facts.getByText(/we do not know if it landed/).waitFor();
    assert.equal(await facts.getByText("Confirmed by the TMS").count(), 0);
    await scan(ops, "desk-facts-uncertain");
    await exact(ops, "Queue").click();
    const item = ops
      .locator(".work > li")
      .filter({ hasText: hidden(server.cases.outage) });
    await item.getByText("Uncertain", { exact: true }).waitFor();
    await exact(item, "Check TMS").click();
    await item.getByRole("alert").waitFor();
    await scan(ops, "desk-queue-outage");
  } finally {
    await control({ offline: false });
  }
  await ops
    .getByText("Every request to the TMS is confirmed.")
    .waitFor({ timeout: 40000 });
  await page
    .locator(".state-line")
    .filter({ hasText: done })
    .waitFor({ timeout: 20000 });
  assert.equal((await timeline("outage")).status, "RESOLVED");
  await close(page);
  await close(ops);
}

async function wrongReschedule(name) {
  const lang = mock ? "en" : "hinglish";
  let date;
  let page;
  if (mock) {
    ({ page, date } = await book(name));
    await agree(page, "en");
    await page.locator(".state-line").filter({ hasText: done }).waitFor();
  } else {
    page = await customer(name); // booked by the journey before this one
    const last = (await timeline(name)).events.find(
      (e) => e.role === "confirmation",
    );
    date = last.text.split(" · ")[1];
  }
  // The customer says the booking is wrong. Nothing is booked a second time.
  const send = words[lang][1];
  await page.getByRole("textbox").fill("This is wrong, I wanted the morning");
  await exact(page, send).click();
  await page.waitForFunction(() => !document.querySelector("form input").value);
  const ops = await desk();
  await ops.getByLabel("status", { exact: true }).selectOption("HANDOFF");
  await find(ops, name);
  await exact(ops, "Timeline").click();
  const facts = ops.locator(".facts");
  await facts.getByText("Book re-attempt · Confirmed").waitFor();
  await ops.locator(".facts summary").focus();
  await ops.keyboard.press("Enter");
  const fact = (label) =>
    facts
      .locator("dl > div")
      .filter({ hasText: label })
      .locator("dd")
      .innerText();
  assert.match(await fact("New delivery slot"), /\d+ \S+ · evening \(IST\)/);
  assert.match(await fact("Payment"), /^COD when delivery failed/);
  assert.equal(await fact("Delivered"), "Not yet known");
  await scan(ops, "desk-facts");
  await ops.keyboard.press("Enter");
  const agreed = ops.getByRole("region", { name: "What was agreed" });
  const line = (label) =>
    agreed
      .locator("dl > div")
      .filter({ hasText: label })
      .locator("dd")
      .innerText();
  const spoken = new Date(date + "T12:00:00+05:30").toLocaleDateString(
    "en-IN",
    {
      timeZone: "Asia/Kolkata",
      weekday: "long",
      day: "numeric",
      month: "long",
    },
  );
  const change = await line("Agreed change");
  assert(change.includes(spoken) && change.includes("evening"), change);
  const written = spoken.replace(",", "");
  assert((await line("We proposed")).includes(written));
  assert((await line("Customer asked")).includes(written));
  assert((await line("Customer replied")).startsWith(words[lang][2]));
  assert.match(await line("TMS answer"), /confirmed/);
  await agreed.getByText(/The customer wrote 1 more message/).waitFor();
  assert((await ops.locator('[data-role="tms"]').count()) >= 2);
  await scan(ops, "desk-wrong-reschedule");
  await exact(ops, "Take over").click();
  await exact(ops, "Hand back").waitFor();
  await exact(ops, "Conversation").click();
  await ops
    .getByLabel("Message", { exact: true })
    .fill("I am correcting this in the TMS.");
  await exact(ops, "Send").click();
  await page.getByText("I am correcting this in the TMS.").waitFor();
  // Another operator can read it, sees who has it, and cannot take it.
  const second = await desk("agent", "phone");
  await find(second, name);
  await second.getByText("lee is handling this conversation").waitFor();
  assert.equal(await exact(second, "Take over").count(), 0);
  await close(second);
  await exact(ops, "Hand back").click();
  await ops.getByText(/Handed back/).waitFor();
  const all = await timeline(name);
  assert.equal(all.events.filter((e) => e.role === "operation").length, 1);
  assert(all.events.some((e) => e.role === "takeover" && e.actor === "lee"));
  if (mock) assert.equal((await writes(name)).length, 1);
  await close(page);
  await close(ops);
}

async function takeoverRace() {
  const [one, two] = await Promise.all([desk("lead"), desk("agent")]);
  await Promise.all([find(one, "race"), find(two, "race")]);
  await exact(two, "Take over").click();
  await exact(two, "Hand back").waitFor();
  await one.getByText("asha is handling this conversation").waitFor();
  const page = await customer("race");
  await page
    .locator(".state-line")
    .filter({ hasText: "support team" })
    .waitFor();
  await say(page, soon);
  assert.equal(
    await page.locator("article:not(.mine)").count(),
    1,
    "assistant is paused",
  );
  // A lead may move it, but is asked first. Leaving it changes nothing.
  await two.getByLabel("Message", { exact: true }).fill("Half a reply");
  await exact(one, "Take over").click();
  await one.getByText("They have not replied yet.").waitFor();
  await scan(one, "desk-take-from-colleague");
  await one.keyboard.press("Enter");
  await one
    .getByText("They have not replied yet.")
    .waitFor({ state: "hidden" });
  assert.equal((await timeline("race")).owner, "asha");
  assert(
    await exact(one, "Take over").evaluate((e) => e === document.activeElement),
  );
  // The session ends while asha is writing. Asha comes back to the same reply.
  const place = two.url();
  await two.route("**/api/ops/**", (r) =>
    r.fulfill({ status: 401, json: { detail: "Unauthorized" } }),
  );
  await two.getByText("Your desk session ended.").waitFor();
  await scan(two, "desk-session-ended");
  await two.unroute("**/api/ops/**");
  assert.equal(two.url(), place);
  await two.getByLabel("Desk token").fill(server.tokens.agent);
  await two.keyboard.press("Enter");
  const half = two.getByLabel("Message", { exact: true });
  await half.waitFor();
  assert.equal(await half.inputValue(), "Half a reply");
  // Asha sees who took it, and keeps the words.
  await exact(one, "Take over").click();
  await exact(one, "Take it from asha").click();
  await exact(one, "Hand back").waitFor();
  await two.getByText("lee took this conversation from you.").waitFor();
  await two.getByText("Half a reply").waitFor();
  await scan(two, "desk-lost-case");
  await exact(two, "Discard").click();
  await two.getByText("Your unsent reply").waitFor({ state: "hidden" });
  // Signing out on purpose leaves nothing for the next person.
  await two.getByRole("button", { name: /^Sign out/ }).click();
  await two.getByLabel("Desk token").waitFor();
  assert.equal(await two.evaluate(() => sessionStorage.length), 0);
  // A reply that fails keeps the draft, also after a refresh.
  await one.route("**/api/ops/conversations/*", (r) =>
    r.request().method() === "POST" ? r.abort() : r.continue(),
  );
  await one.getByLabel("Message", { exact: true }).fill("Can I help?");
  await one.keyboard.press("Enter");
  await one.getByText(/Draft saved/).waitFor();
  await one.unroute("**/api/ops/conversations/*");
  await one.reload();
  await one.getByLabel("Message", { exact: true }).waitFor();
  await exact(one, "Send").click();
  await page.getByText("Can I help?").waitFor();
  await exact(one, "Hand back").click();
  await one.getByText(/Handed back/).waitFor();
  const viewer = await desk("viewer");
  await find(viewer, "race");
  await viewer.getByText("Assistant active · Read only").waitFor();
  assert.equal(
    await viewer.getByRole("link", { name: /Open chat/ }).count(),
    0,
  );
  for (const p of [one, two, page, viewer]) await close(p);
}

async function help() {
  const page = await customer("help");
  const line = (text) =>
    page.locator(".state-line").filter({ hasText: text }).waitFor();
  // The suggestion only fills the box. The customer still has to send it.
  await exact(page, "I want to talk to a person").click();
  const box = page.getByRole("textbox");
  assert.equal(await box.inputValue(), "I want to talk to a person");
  assert.equal(await page.locator("article.mine").count(), 0);
  await say(page, null);
  await line("You are waiting for a person");
  await scan(page, "chat-waiting");
  await say(page, "The gate is locked");
  await line("Nobody has replied to it yet");
  await page.reload();
  await line("Nobody has replied to it yet");
  const one = await desk("agent");
  await find(one, "help");
  await exact(one, "Take over").click();
  await exact(one, "Hand back").waitFor();
  await one.getByLabel("Message", { exact: true }).fill("Which gate?");
  await one.keyboard.press("Enter");
  await page.getByText("Which gate?").waitFor();
  await line("support team");
  await say(page, "The north gate");
  await line("Nobody has replied to it yet");
  // The numbers above load later and must not push the newest message away.
  await one.setViewportSize({ width: 1360, height: 720 });
  await one.route("**/api/ops/pilot*", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.continue();
  });
  await one.reload();
  await one.getByText("The north gate").waitFor();
  assert.equal(await one.locator(".metrics").count(), 0);
  await one.locator(".metrics").waitFor();
  await one.unrouteAll({ behavior: "ignoreErrors" });
  await one.waitForFunction(() => {
    const box = document.querySelector(".history");
    const last = [...box.querySelectorAll("article")].at(-1);
    return (
      box.scrollHeight > box.clientHeight &&
      last.getBoundingClientRect().bottom <= box.getBoundingClientRect().bottom
    );
  });
  await exact(one, "Hand back").click();
  await line("The assistant answers again");
  await say(page, soon);
  await exact(page, "Yes").waitFor();
  for (const p of [one, page]) await close(p);
}

async function urgentFirst() {
  const page = await customer("urgent");
  await say(page, "I want to talk to a person");
  await page.getByText("Our delivery desk will review this").waitFor();
  const agent = await desk("agent");
  const scope = (p, name) =>
    p
      .getByRole("group", { name: "Cases to show" })
      .getByRole("button", { name });
  const rows = agent.locator(".row");
  const mine = line(agent, "urgent");
  // It is above the quiet cases without any filter.
  await mine.getByText(/^Waiting \d+[sm]$/).waitFor();
  const labels = await rows
    .locator("small:nth-child(2)")
    .evaluateAll((all) => all.map((e) => e.className === "urgent"));
  assert.deepEqual(
    labels,
    [...labels].sort((a, b) => b - a),
    "urgent first",
  );
  await scope(agent, /Needs attention \d/).click();
  await mine.waitFor();
  assert.equal(await rows.count(), await agent.locator(".row .urgent").count());
  await scan(agent, "desk-urgent");
  await mine.click();
  await exact(agent, "Take over").click();
  await exact(agent, "Hand back").waitFor();
  await agent.getByLabel("Message", { exact: true }).fill("How can I help?");
  await agent.keyboard.press("Enter");
  await page.getByText("How can I help?").waitFor();
  // Answered, so it leaves the list by itself and stays under Mine.
  await mine.waitFor({ state: "detached" });
  await scope(agent, /Mine \d/).click();
  await mine.waitFor();
  // The customer writes again and is waiting again.
  await say(page, "Please hurry");
  await mine.getByText(/^Waiting \d+s$/).waitFor();
  await agent.getByRole("searchbox").fill("zz-nothing");
  await agent.getByText(/No matching shipments/).waitFor();
  await agent.route("**/api/ops/conversations?*", async (r) => {
    const reply = await r.fetch();
    const body = await reply.json();
    body.items = [];
    body.count = body.views.attention = 0;
    await r.fulfill({ response: reply, json: body });
  });
  await exact(agent, "Clear filters").click();
  await scope(agent, "Needs attention 0").click();
  await agent.getByText(/Nobody is waiting/).waitFor();
  const viewer = await desk("viewer");
  await scope(viewer, /Needs attention/).waitFor();
  assert.equal(await scope(viewer, /Mine/).count(), 0);
  for (const p of [agent, page, viewer]) await close(p);
}

async function filters() {
  const page = await desk();
  const total = async () =>
    Number(
      (await page.locator(".filters h2 span").innerText()).replace(/\D/g, ""),
    );
  const settled = () => page.locator('.rows[aria-busy="false"]').waitFor();
  const all = await total();
  await page.getByRole("searchbox").fill("zz-nothing");
  await page.getByText(/No matching shipments/).waitFor();
  await scan(page, "desk-empty");
  await exact(page, "Clear filters").click();
  await page.locator(".row").first().waitFor();
  assert.equal(await total(), all);
  for (const [field, value, shown] of [
    ["language", "ta", "Tamil"],
    ["reason", "ADDRESS_ISSUE", "Address issue"],
    ["status", "NOT_CONTACTED", "Not contacted yet"],
    ["brand", "Example", "Example"],
  ]) {
    await page.getByLabel(field, { exact: true }).selectOption(value);
    await page.waitForTimeout(300);
    await settled();
    const rows = await page.locator(".row").allInnerTexts();
    assert(
      rows.every((r) => r.includes(shown)),
      field,
    );
  }
  await exact(page, "Clear filters").click();
  await page.locator(".row").first().waitFor();
  await exact(page, "Next").click();
  await page.getByText(/^41–/).waitFor();
  await exact(page, "Previous").click();
  await page.getByText(/^1–40/).waitFor();
  await page.route("**/api/ops/conversations?*", (r) => r.abort());
  await page
    .getByRole("alert")
    .getByText(/Connection interrupted/)
    .waitFor();
  assert(
    (await page.locator(".row").count()) > 0,
    "rows stay readable offline",
  );
  await page.unroute("**/api/ops/conversations?*");
  await exact(page.getByRole("alert"), "Retry").click();
  await page.getByRole("alert").waitFor({ state: "detached" });
  await close(page);
}

async function place() {
  const page = await desk("agent");
  const { id, awb } = server.cases.place;
  const query = () => Object.fromEntries(new URL(page.url()).searchParams);
  const shows = (want) =>
    page.waitForFunction(
      (w) => location.search === w,
      want ? "?" + new URLSearchParams(want) : "",
    );
  const status = page.getByLabel("status", { exact: true });
  const language = page.getByLabel("language", { exact: true });
  const search = page.getByRole("searchbox");
  const thread = page.locator(".thread article").first();
  const row = line(page, "place");

  // Combined filters and a search all survive a refresh.
  await status.selectOption("NOT_CONTACTED");
  await language.selectOption("en");
  await search.fill(awb);
  await row.waitFor();
  await page.waitForFunction(
    () => document.querySelectorAll(".row").length === 1,
  );
  await row.click();
  await thread.waitFor();
  const ref = query().open;
  assert(ref && ref !== id, "the address holds the desk's own reference");
  await page.reload();
  await thread.waitFor();
  assert.equal(await status.inputValue(), "NOT_CONTACTED");
  assert.equal(await language.inputValue(), "en");
  assert.equal(await search.inputValue(), awb);
  // An agent never gets the customer's link, where nothing is hidden.
  assert.equal(await page.getByRole("link", { name: /chat|inbox/i }).count(), 0);
  assert(!(await page.content()).includes(id));
  // Neither the search nor the customer's link is ever in the address.
  assert(!page.url().includes(awb) && !page.url().includes(id));

  // Back closes the case onto its row, then undoes one filter at a time.
  await page.goBack();
  await thread.waitFor({ state: "detached" });
  assert(await row.evaluate((e) => e === document.activeElement));
  await page.goForward();
  await thread.waitFor();
  await page.goBack();
  await page.goBack();
  await shows({ status: "NOT_CONTACTED" });
  assert.equal(await language.inputValue(), "");
  await page.goBack();
  await shows(null);
  assert.equal(await status.inputValue(), "");

  // Pages too, and a refresh stays on the page.
  await exact(page, "Clear filters").click();
  await exact(page, "Next").click();
  await page.getByText(/^41–/).waitFor();
  await page.reload();
  await page.getByText(/^41–/).waitFor();
  await page.goBack();
  await page.getByText(/^1–40/).waitFor();

  // The Inbox button leaves no closed case behind for Back to reopen.
  await page.setViewportSize(sizes.phone);
  await page.locator(".row").first().click();
  await thread.waitFor();
  await page.getByRole("button", { name: /Inbox/ }).last().click();
  await thread.waitFor({ state: "detached" });
  assert.equal(query().open, undefined);
  await page.setViewportSize(sizes.desktop);

  await exact(page, "Queue").click();
  await page.getByRole("region", { name: "Queue", exact: true }).waitFor();
  await page.reload();
  await page.getByRole("region", { name: "Queue", exact: true }).waitFor();
  await page.goBack();
  await page.locator(".row").first().waitFor();

  // A stale page, edited values and a case that is not here.
  await page.goto(server.origin + "/ops?page=999");
  await page.waitForFunction(() => !location.search.includes("999"));
  await page.locator(".row").first().waitFor();
  await page.goto(server.origin + "/ops?status=NOPE&view=x&page=-1&open=abc");
  await page.getByText(/^1–40/).waitFor();
  assert.equal(await status.inputValue(), "");
  await page.goto(
    server.origin + "/ops?open=00000000-0000-4000-8000-000000000000",
  );
  await page.getByText(/not available on this desk/).waitFor();
  await scan(page, "desk-missing");
  await page.keyboard.press("Enter");
  await page.getByText(/not available on this desk/).waitFor({
    state: "detached",
  });

  // A shared link opens after sign in, for a viewer too, without the customer's id.
  await page.goto(server.origin + "/ops?open=" + ref);
  await thread.waitFor();
  await search.fill("private");
  await page.getByRole("button", { name: /^Sign out/ }).click();
  await page.getByLabel("Desk token").waitFor();
  assert.equal(
    await page.evaluate(() => sessionStorage.length),
    0,
    "signing out forgets the search",
  );
  const viewer = await open("desktop");
  await viewer.goto(server.origin + "/ops?open=" + ref);
  await viewer.getByLabel("Desk token").fill(server.tokens.viewer);
  await viewer.keyboard.press("Enter");
  await viewer.locator(".thread article").first().waitFor();
  assert(!(await viewer.content()).includes(id));
  for (const p of [page, viewer]) await close(p);
}

async function personal() {
  const street = "Flat 302, Lake Road, near SBI ATM, 560038";
  const { id, ref, awb } = server.cases.privacy;
  const chat = await customer("privacy");
  await say(chat, "My address is " + street);
  await chat.getByText(/Lake Road.*Bengaluru, 560038\?/).waitFor();
  const page = await desk("lead");
  // Nothing hidden may reach the browser before it is asked for.
  const sent = [];
  page.on("response", (r) => {
    if (r.url().includes("/api/ops/") && !r.url().endsWith("/reveal"))
      r.text().then(
        (t) => sent.push(t),
        () => {},
      );
  });
  await page.reload();
  await find(page, "privacy");
  await page.locator("article").getByText("[Address hidden]").nth(1).waitFor();
  const secrets = ["Lake Road", "560038", "SBI ATM", awb, id];
  const visible = async (p) => {
    const html = await p.locator(".thread").innerHTML();
    return secrets.filter((x) => html.includes(x));
  };
  assert.deepEqual(await visible(page), []);
  await exact(page, "Timeline").click();
  await page.locator(".audit").waitFor();
  assert.deepEqual(await visible(page), []);
  await scan(page, "desk-hidden");
  await exact(page, "Show details").focus();
  await page.keyboard.press("Enter");
  await page.locator(".audit").getByText(street).waitFor();
  await page.getByText("Personal details shown").waitFor();
  assert.deepEqual(await visible(page), secrets);
  assert.equal(
    await page.evaluate(() => document.activeElement.innerText),
    "Hide",
    "showing keeps the focus",
  );
  // A later message stays hidden until it is asked for.
  await say(chat, "Sorry, House 9, Hill Road, 560001");
  await exact(page, "Show new messages").click();
  await page.locator(".audit").getByText(/House 9, Hill Road/).first().waitFor();
  await exact(page, "Hide").click();
  assert.deepEqual(await visible(page), []);
  // So does everything after a refresh.
  await exact(page, "Show details").click();
  await page.getByRole("link", { name: /Open chat/ }).waitFor();
  await page.reload();
  await exact(page, "Show details").waitFor();
  assert.deepEqual(await visible(page), []);
  assert(sent.length > 3);
  for (const secret of secrets)
    assert(!sent.some((t) => t.includes(secret)), "sent early: " + secret);
  const log = (await timeline("privacy")).events.filter(
    (e) => e.role === "reveal",
  );
  assert.deepEqual(
    log.map((e) => e.actor),
    ["lee", "lee", "lee"],
  );
  for (const role of ["agent", "viewer"]) {
    const other = await desk(role);
    await find(other, "privacy");
    await other.getByText(/A lead can show them/).waitFor();
    assert.equal(await exact(other, "Show details").count(), 0);
    assert.deepEqual(await visible(other), []);
    const refused = await fetch(
      `${server.origin}/api/ops/conversations/${ref}/reveal`,
      {
        method: "POST",
        headers: { Authorization: "Bearer " + server.tokens[role] },
      },
    );
    assert.equal(refused.status, 403);
    await close(other);
  }
  for (const p of [page, chat]) await close(p);
}

async function keyboard() {
  const page = await open("desktop");
  const focused = () =>
    page.evaluate(() => {
      const el = document.activeElement;
      const style = getComputedStyle(el);
      return {
        end: el === document.body,
        name: el.getAttribute("aria-label") || el.innerText || el.value || "",
        ring:
          style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 2,
      };
    });
  async function tab(until, limit = 40) {
    for (let i = 0; i < limit; i++) {
      await page.keyboard.press("Tab");
      const now = await focused();
      if (now.end) continue; // past the last control, the browser starts again
      assert(now.ring, "no visible focus on " + now.name);
      if (until.test(now.name)) return;
    }
    throw new Error("cannot reach " + until);
  }
  await page.goto(server.origin + "/ops");
  await page.getByLabel("Desk token").waitFor();
  await tab(/Operations/);
  await page.keyboard.press("Tab");
  await page.keyboard.type(server.tokens.lead);
  await page.keyboard.press("Enter");
  await page.locator(".row").first().waitFor();
  await tab(/Search shipments/);
  await page.keyboard.type(server.cases.keyboard.awb);
  await page.waitForFunction(
    () => document.querySelectorAll(".row").length === 1,
  );
  await tab(new RegExp(hidden(server.cases.keyboard)));
  await page.keyboard.press("Enter");
  await page.locator(".thread article").first().waitFor();
  await tab(/Take over/);
  await page.keyboard.press("Enter");
  await exact(page, "Hand back").waitFor();
  await page.waitForFunction(() => document.activeElement?.tagName === "INPUT");
  await page.keyboard.type("Hello from the desk");
  await page.keyboard.press("Enter");
  await page.getByText("Hello from the desk").waitFor();
  await tab(/Hand back/, 60);
  await page.keyboard.press("Enter");
  await exact(page, "Take over").waitFor();
  await page.waitForFunction(
    () => document.activeElement?.innerText === "Take over",
  );
  await tab(/Timeline/);
  await page.keyboard.press("Space");
  await page.getByText("The customer has not confirmed any change").waitFor();
  await close(page);
  // The customer's side, without a mouse.
  const chat = await customer("keyboard", "desktop");
  await chat.keyboard.press("Tab");
  await chat.keyboard.type("h"); // the closed list picks by first letter: Hinglish
  await exact(chat, "Bhejein").waitFor();
  assert.equal(
    await chat.evaluate(() => document.activeElement.tagName),
    "SELECT",
    "choosing a language keeps the focus",
  );
  await chat.getByRole("textbox").focus();
  await chat.keyboard.type("Thanks");
  await chat.keyboard.press("Enter");
  await chat.locator("article.mine").waitFor();
  await close(chat);
}

// A control that goes away must not send the person back to the top of the page.
async function focusKept() {
  const at = (page) =>
    page.evaluate(() => {
      const el = document.activeElement;
      return el === document.body
        ? "lost"
        : (el.getAttribute("aria-label") || el.innerText || el.tagName).trim();
    });
  const press = async (page, name, expected) => {
    const button = exact(page, name).first();
    await button.focus();
    await page.keyboard.press("Enter");
    await page.waitForTimeout(600);
    assert.match(await at(page), expected, "after " + name);
  };
  const chat = await customer("focus", "phone");
  await press(chat, "I want to pay online", /^Message$/);
  await chat.getByRole("textbox").fill(soon);
  await chat.keyboard.press("Enter");
  await exact(chat, "Change day or time").waitFor();
  await press(chat, "Change day or time", /\d/);
  // A finger must not open the keyboard on the screen by surprise.
  await exact(chat, "No").click();
  await say(chat, "STOP");
  await chat.locator(".state-line").waitFor();
  await chat.waitForFunction(() =>
    document.activeElement.matches(".history[role=log]"),
  );
  await close(chat);

  const ops = await desk("lead");
  await ops.getByRole("searchbox").fill("BULK00");
  await press(ops, "Clear filters", /^All$/);
  await press(ops, "What these numbers mean", /^What these numbers mean$/);
  await press(ops, "Metrics", /^Metrics$/);
  assert.equal(await ops.title(), "Metrics · Rescue desk · Dellivery");
  await press(ops, "Inbox", /^Inbox$/);
  await ops.locator(".row").first().waitFor();
  // The last page turns Next off. It stays in reach, and pressing it does nothing.
  await press(ops, "Next", /^Next$/);
  await press(ops, "Next", /^Next$/);
  await ops.waitForFunction(() =>
    [...document.querySelectorAll("aside footer button")]
      .at(-1)
      .matches('[aria-disabled="true"]'),
  );
  const last = await ops.locator("aside footer span").innerText();
  await press(ops, "Next", /^Next$/);
  assert.equal(await ops.locator("aside footer span").innerText(), last);
  // A refused request on the queue: open the note, cancel, open it again, save.
  let left = true;
  await ops.route(/\/api\/ops\/queue/, async (route) => {
    if (route.request().method() === "POST") left = false;
    const real = await ops.request.get(server.origin + "/api/ops/queue", {
      headers: { Authorization: "Bearer " + server.tokens.lead },
    });
    const item = {
      identity: "example",
      conversation: null,
      awb: "EXAMPLE",
      brand: null,
      action: "address",
      state: "failed",
      status: "rejected",
      attempts: 1,
      error: null,
      created: new Date().toISOString(),
      checked_at: null,
      finding: null,
    };
    const handoffs = { waiting: 0, oldest_seconds: null };
    await route.fulfill({
      json: { ...(await real.json()), handoffs, items: left ? [item] : [] },
    });
  });
  await exact(ops, "Queue").click();
  await exact(ops, "Mark handled").waitFor();
  await press(ops, "Mark handled", /^What was done$/);
  await press(ops, "Cancel", /^Mark handled$/);
  await press(ops, "Mark handled", /^What was done$/);
  await ops.keyboard.type("Told the TMS team");
  await ops.keyboard.press("Enter");
  await ops.getByText("Every request to the TMS is confirmed.").waitFor();
  // The row is gone. The focus stays on this page, on the nearest thing left.
  assert(await ops.evaluate(() => !!document.activeElement.closest(".queue")));
  await ops.unrouteAll({ behavior: "ignoreErrors" });
  await close(ops);
}

// 320 by 256 is a laptop at 400% zoom. 844 by 390 is a phone on its side.
async function reflow() {
  const page = await customer("zoom", "small");
  const inside = (selector) =>
    page.locator(selector).evaluate((el) => {
      const box = el.getBoundingClientRect();
      return box.top >= 0 && box.bottom <= innerHeight + 1;
    });
  await page.setViewportSize({ width: 320, height: 256 });
  await page.reload();
  await page.locator("article").first().waitFor();
  for (const part of [".sandbox", ".welcome", ".choices", "form"])
    assert(await page.locator(part).isVisible(), part + " is hidden at 400%");
  // Nothing is squeezed into a small box: the page itself scrolls.
  assert(
    await page
      .locator(".history")
      .evaluate((el) => el.clientHeight >= el.scrollHeight - 1),
  );
  await page.getByRole("textbox").focus();
  assert(await inside("form input"), "the reply box can be reached");
  await scan(page, "chat-zoom");
  await page.setViewportSize({ width: 844, height: 390 });
  assert(await inside("form"), "the reply box fits on a phone on its side");
  const tall = (await page.locator(".history").boundingBox()).height;
  assert(tall > 90, "messages on a phone on its side: " + tall);
  await scan(page, "chat-side");
  // Spacing that a reader may choose for themselves.
  await page.setViewportSize(sizes.small);
  await page.evaluate(() => {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(
      "*{line-height:1.5!important;letter-spacing:.12em!important;word-spacing:.16em!important}",
    );
    document.adoptedStyleSheets = [sheet];
  });
  assert(await inside("form"));
  await scan(page, "chat-spaced");
  assert.deepEqual(
    await page
      .getByRole("button")
      .evaluateAll((all) =>
        all
          .filter((b) => b.scrollWidth > b.clientWidth + 1)
          .map((b) => b.innerText),
      ),
    [],
  );
  await close(page);
  const ops = await desk("lead", "desktop");
  await ops.setViewportSize({ width: 844, height: 390 });
  const [nav, list] = await Promise.all(
    ["nav", ".workspace"].map((c) => ops.locator(c).first().boundingBox()),
  );
  assert(nav.y + nav.height <= list.y + 1, "nothing covers the top bar");
  assert.equal(await ops.locator(".period").isVisible(), false);
  await scan(ops, "desk-side");
  await close(ops);
}

async function senses() {
  const untagged = (page) =>
    page.evaluate(() => {
      const wrong = [];
      const walk = document.createTreeWalker(
        document.body,
        NodeFilter.SHOW_TEXT,
      );
      while (walk.nextNode()) {
        const { data, parentElement } = walk.currentNode;
        const lang = parentElement.closest("[lang]").lang;
        const wanted = /[\u0b80-\u0bff]/.test(data)
          ? /^ta/
          : /[\u0900-\u097f]/.test(data)
            ? /^hi(-IN)?$/
            : /[a-z]{4}/i.test(data)
              ? /^(en|hi-Latn)/
              : /./;
        if (!wanted.test(lang)) wrong.push(lang + ": " + data);
      }
      return wrong;
    });
  // An edge of 3:1, and 16px so that an iPhone does not zoom the page.
  const fields = (page) =>
    page.locator("input, select").evaluateAll((all) => {
      const light = (color) =>
        color
          .match(/[\d.]+/g)
          .slice(0, 3)
          .map((v) => v / 255)
          .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
          .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
      return all
        .filter((el) => el.getClientRects().length)
        .filter((el) => {
          const style = getComputedStyle(el);
          const edge = 1.05 / (light(style.borderTopColor) + 0.05);
          return edge < 3.4 || parseFloat(style.fontSize) < 16;
        })
        .map((el) => el.getAttribute("aria-label") || el.name || el.tagName);
    });
  for (const lang of ["en", "hinglish", "hi", "ta"]) {
    const page = await customer(lang + "/address");
    assert.deepEqual(await untagged(page), [], lang);
    assert.deepEqual(await fields(page), [], lang);
    assert.equal(
      await page.locator(".history").getAttribute("aria-label"),
      words[lang][0],
    );
    await close(page);
  }
  const page = await open();
  await page.goto(server.origin);
  await exact(page, "Start a demo chat →").waitFor();
  assert.deepEqual(await untagged(page), []);
  assert.deepEqual(await fields(page), []);
  await page.goto(server.origin + "/inbox/" + server.cases["ta/rto"].id);
  await page.locator("article").waitFor();
  assert.deepEqual(await untagged(page), []);
  await close(page);
  const ops = await desk("lead", "phone");
  assert.deepEqual(await fields(ops), []);
  // High contrast removes colours, so the chosen view needs a line.
  await ops.emulateMedia({ forcedColors: "active" });
  const line = (name) =>
    exact(ops, name).evaluate((b) => getComputedStyle(b).outlineStyle);
  assert.equal(await line("Inbox"), "solid");
  assert.equal(await line("Queue"), "none");
  await ops.emulateMedia({ forcedColors: "none" });
  await exact(ops, "Metrics").click();
  await ops.getByText("Returned / dispatched shipments").waitFor();
  assert.deepEqual(await fields(ops), []);
  // Nothing moves by itself, so there is nothing to reduce.
  assert.equal(
    await ops.evaluate(
      () =>
        [...document.querySelectorAll("*")].filter((el) => {
          const s = getComputedStyle(el);
          return (
            parseFloat(s.transitionDuration) > 0 ||
            parseFloat(s.animationDuration) > 0
          );
        }).length,
    ),
    0,
  );
  await close(ops);
}

async function demo() {
  for (const size of ["desktop", "phone", "small"]) {
    const page = await open(size);
    await page.goto(server.origin);
    const start = exact(page, "Start a demo chat →");
    await start.waitFor();
    await scan(page, "entry-demo-" + size);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    await close(page);
  }
  const page = await open();
  await page.goto(server.origin);
  const start = exact(page, "Start a demo chat →");
  // The first of two on the first page. The other is in the footer.
  const code = page.getByRole("link", { name: "Source code on GitHub" }).first();
  const repo = "https://github.com/Aashik1701/ndr-rescue-agent";
  // Nobody should look for a demo chat on the desk, or miss where the code is.
  await page.getByText("does not appear under Operations").waitFor();
  assert.equal(await code.getAttribute("href"), repo);
  const seen = await code.boundingBox();
  assert(seen.y + seen.height < 844, "the code link needs no scrolling");
  // A failure says so and leaves the button ready.
  await page.route("**/api/demo", (r) =>
    r.request().method() === "POST"
      ? r.fulfill({
          status: 503,
          json: {
            detail: "The demo could not start just now. Please try again.",
          },
        })
      : r.continue(),
  );
  await start.click();
  await page.getByRole("alert").getByText("could not start").waitFor();
  await page.unroute("**/api/demo");
  // The real thing, in Tamil, with the keyboard.
  await page.getByLabel("Why delivery failed").selectOption("ADDRESS_ISSUE");
  await page.getByLabel("Chat language").selectOption("ta");
  await start.focus();
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/chat\/[0-9a-f-]{36}$/);
  await page.locator("article").first().getByText("வீட்டு எண்").waitFor();
  await page.getByText("not on the operations desk").waitFor();
  assert.equal(await code.getAttribute("href"), repo);
  await scan(page, "chat-demo");
  // Sideways, the note still leaves room to read and reply.
  await page.setViewportSize({ width: 844, height: 390 });
  await page.getByRole("textbox").click();
  const box = await page.getByRole("textbox").boundingBox();
  assert(box.y > 0 && box.y + box.height <= 390, "the reply box is in view");
  await scan(page, "chat-demo-sideways");
  await page.setViewportSize(sizes.phone);
  // Back from the chat, the button works again.
  await page.goBack();
  await start.waitFor();
  assert(await start.isEnabled());
  // The desk side points a visitor without a token to the demo.
  await exact(page, "Operations").click();
  await page.getByText("No token?").waitFor();
  assert.equal(await start.count(), 0);
  await page.getByText("not on this desk").waitFor();
  assert.equal(await code.getAttribute("href"), repo);
  await scan(page, "entry-ops");
  await close(page);
  // On the desk: the code is linked, a search explains, and its own chats say nothing.
  const agent = await desk("agent");
  await agent.getByRole("link", { name: "Source code on GitHub" }).waitFor();
  await agent.getByRole("searchbox").fill("DEMO0");
  await agent.getByText("Demo chats are kept apart").waitFor();
  await scan(agent, "desk-no-demo");
  await close(agent);
  const own = await customer("narrow", "small");
  await own.getByText("Sandbox chat").waitFor();
  assert.equal(await own.getByText("operations desk").count(), 0);
  await close(own);
}

async function entry() {
  const page = await open();
  const home = server.origin + "/";
  const field = (name) => page.getByLabel(name);
  const focused = () => page.evaluate(() => document.activeElement?.outerHTML);
  // The form does not wait for a slow health check.
  await page.route("**/api/health", async (r) => {
    await new Promise((done) => setTimeout(done, 3000));
    await r.continue();
  });
  const start = Date.now();
  await page.goto(home);
  await field("Chat link").waitFor();
  assert(Date.now() - start < 2500, "form waited for the health check");
  await page.getByText("No real messages are sent").waitFor();
  // Nothing, then half a link. The text stays and the box gets the focus.
  await exact(page, "Open customer chat →").click();
  await page.getByRole("alert").getByText("Paste your chat link").waitFor();
  const link = server.origin + "/chat/" + server.cases.narrow.id;
  await field("Chat link").fill(link.slice(0, -4));
  await page.keyboard.press("Enter");
  await page.getByRole("alert").getByText("not complete").waitFor();
  assert.equal(await field("Chat link").inputValue(), link.slice(0, -4));
  assert.match(await focused(), /aria-invalid="true"/);
  assert.match(await focused(), /aria-describedby="problem about"/);
  await scan(page, "entry-error");
  // A link copied with extra characters still opens.
  await field("Chat link").fill(`  ${link}/?from=message `);
  await page.keyboard.press("Enter");
  await page.locator("article").first().waitFor();
  // Links that cannot work: one page, focus on its heading, no more requests.
  let asked = 0;
  page.on("request", (r) => (asked += r.url().includes("/api/chat/")));
  for (const [path, title, status] of [
    ["chat/not-a-link", "We cannot open this chat", 404],
    ["chat/", "We cannot open this chat", 404],
    ["inbox/not-a-link", "We cannot open this chat", 404],
    ["help", "Page not found", 404],
    [
      "chat/" + "0".repeat(8) + "-0000-4000-8000-" + "0".repeat(12),
      "We cannot open this chat",
      200,
    ],
  ]) {
    asked = 0;
    const reply = await page.goto(home + path);
    assert.equal(reply.status(), status, path);
    await page.getByRole("heading", { name: title }).waitFor();
    assert.match(await focused(), /^<h1/);
  }
  await page.waitForTimeout(5000);
  assert.equal(asked, 1, "an unknown link is asked for once");
  await scan(page, "chat-missing");
  await page.getByRole("link", { name: "Enter another link" }).click();
  await field("Chat link").waitFor();
  // The desk says what went wrong, and keeps the token that was typed.
  await exact(page, "Operations").click();
  await field("Desk token").fill("wrong");
  await page.keyboard.press("Enter");
  await page.getByRole("alert").getByText("not accepted").waitFor();
  await page.route("**/api/ops/**", (r) =>
    r.fulfill({ status: 503, json: {} }),
  );
  await page.keyboard.press("Enter");
  await page.getByRole("alert").getByText("not available").waitFor();
  await page.unroute("**/api/ops/**");
  await page.route("**/api/ops/**", (r) => r.abort());
  await page.keyboard.press("Enter");
  await page.getByRole("alert").getByText("Cannot reach").waitFor();
  await page.unroute("**/api/ops/**");
  assert.equal(await field("Desk token").inputValue(), "wrong");
  await field("Desk token").fill(server.tokens.viewer);
  await page.keyboard.press("Enter");
  await page.locator(".row").first().waitFor();
  await close(page);
}

/** Someone who never got the greeting has not ignored it, on any screen. */
async function contact() {
  const test = (body) =>
    fetch(server.origin + "/__test__", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  const chat = await customer("silent");
  for (const name of ["unseen", "silent"])
    await test({ silence: server.cases[name].id });
  const helped = await customer("waiting");
  await say(helped, "I want to talk to a person");
  const page = await desk("agent");
  const row = (name) => line(page, name);
  const status = page.getByLabel("status", { exact: true });
  const badges = async (value, badge, name) => {
    await status.selectOption(value);
    await row(name).waitFor();
    const all = await page.locator(".row em").allInnerTexts();
    assert(
      all.length && all.every((t) => t === badge),
      value + " " + new Set(all),
    );
  };
  await badges("NOT_CONTACTED", "Not contacted yet", "unseen");
  await row("unseen")
    .getByText(/^Failed .+ ago$/)
    .waitFor();
  await badges("NO_REPLY", "No reply", "silent");
  await row("silent").click();
  await page.getByText(/The customer has not replied/).waitFor();
  assert.equal(await page.getByText(/waiting for a person/).count(), 0);
  await page.goBack();
  // The badge, the filter and the queue mean the same thing by "needs help".
  await badges("HANDOFF", "Needs help", "waiting");
  await exact(page, "Queue").click();
  const item = page.locator(".work li").filter({
    hasText: hidden(server.cases.waiting),
  });
  await item.getByText(/^Waiting \d+[sm]$/).waitFor();
  assert.equal(await page.getByText(/^Nobody is waiting, and/).count(), 0);
  await scan(page, "desk-queue");
  await exact(page, "Show cases: No reply").click();
  await row("silent").waitFor();
  assert.equal(await status.inputValue(), "NO_REPLY");
  await exact(page, "Queue").click();
  await item.getByRole("button", { name: "Open case" }).click();
  await exact(page, "Take over").waitFor();
  // The figures above the inbox: nobody silent was never reached.
  await page.reload();
  const figure = async (name) =>
    (
      await page
        .locator(".metrics > div")
        .filter({ has: page.getByText(name, { exact: true }) })
        .innerText()
    )
      .match(/\d+/g)
      .map(Number);
  await page.locator(".metrics").waitFor();
  const [reached, all] = await figure("Greeting reached");
  const [unseen] = await figure("Not contacted yet");
  const [silent, of] = await figure("No reply");
  assert(silent >= 1 && unseen >= 1 && of === reached && silent <= reached);
  assert(reached + unseen <= all, [reached, unseen, all].join());
  for (const p of [chat, helped, page]) await close(p);
}

async function honestMetrics() {
  const page = await desk("viewer");
  const strip = page.locator(".metrics");
  await strip.getByText("Rescued").waitFor();
  // No booking is seven days old, so there is no rate to show.
  const rescued = strip.locator("div").filter({ hasText: "Rescued" });
  assert.match(await rescued.innerText(), /Not yet known/);
  // The meaning opens in place. The inbox stays where it was.
  await exact(page, "What these numbers mean").click();
  const meanings = page.getByRole("region", {
    name: "What these numbers mean",
  });
  await meanings.getByText(/have not ignored us/).waitFor();
  assert((await page.locator(".row").count()) > 0);
  await scan(page, "desk-meanings");
  await exact(page, "What these numbers mean").click();
  await meanings.waitFor({ state: "detached" });
  await exact(page, "Metrics").click();
  await page.getByRole("heading", { name: "Summary" }).waitFor();
  const figure = (name) =>
    page
      .locator(".figures > div")
      .filter({ has: page.getByText(name, { exact: true }) })
      .innerText();
  assert.match(await figure("Rescued"), /DELIVERED/);
  assert.match(await figure("No reply"), /^No reply\n+\d+ of \d+ reached/);
  assert.match(await figure("Model cost"), /No model is connected/);
  // The period is in the address, so a refresh and a shared link keep it.
  const period = page.getByLabel("Shipments received");
  await period.selectOption("today");
  await page.getByText(/received .+ Counted at/).waitFor();
  await page.reload();
  await page.getByText(/received .+ Counted at/).waitFor();
  assert.equal(await period.inputValue(), "today");
  await period.selectOption("dates");
  await page.getByLabel("First day").fill("2026-01-02");
  await page.getByLabel("Last day").fill("2026-01-03");
  await page.getByText("No shipments were received in this period.").waitFor();
  await scan(page, "desk-metrics-empty");
  await page.getByLabel("Last day").fill("2026-01-01");
  await page.getByText("The first day is after the last day.").waitFor();
  await period.selectOption("");
  await page.getByText("Returned / dispatched shipments").waitFor();
  // Losing the connection keeps the old numbers and says so.
  await page.route("**/api/ops/pilot*", (r) => r.abort());
  await period.selectOption("month");
  await page
    .getByText(/Connection interrupted/)
    .first()
    .waitFor();
  await page.unroute("**/api/ops/pilot*");
  await close(page);
}

async function layouts() {
  for (const size of Object.keys(sizes)) {
    const chat = await customer("narrow", size);
    await scan(chat, `chat-${size}`);
    if (size === "small") {
      await pickSlot(chat, "en");
      await say(chat, null);
      await exact(chat, "Yes").waitFor();
      await scan(chat, "chat-confirm-small");
      const box = await chat.locator(".history").boundingBox();
      assert(box.height > 150, "messages stay readable: " + box.height);
      const low = await chat
        .locator(".choices button, form button, header select")
        .evaluateAll((all) => all.map((b) => b.getBoundingClientRect().height));
      assert(
        low.every((h) => h >= 44),
        "touch targets " + low,
      );
    }
    await close(chat);
    const ops = await desk("lead", size);
    await scan(ops, `desk-inbox-${size}`);
    const [list, row] = await Promise.all(
      [".rows", ".row"].map((c) => ops.locator(c).first().boundingBox()),
    );
    assert(list.height >= row.height, "a case fits in the list: " + size);
    const out = await ops.locator("nav > button").evaluate((b) => {
      const box = b.getBoundingClientRect();
      return b.scrollWidth <= b.clientWidth && box.right <= innerWidth;
    });
    assert(out, "Sign out fits: " + size);
    await find(ops, "narrow");
    await ops.getByText("No change requested").click();
    await ops.getByText(/Nothing has been sent to the TMS/).waitFor();
    await scan(ops, `desk-facts-${size}`);
    await ops.getByText("No change requested").click();
    await scan(ops, `desk-case-${size}`);
    await exact(ops, "Show details").click();
    await exact(ops, "Hide").waitFor();
    await scan(ops, `desk-shown-${size}`);
    await exact(ops, "Hide").click();
    await exact(ops, "Timeline").click();
    await scan(ops, `desk-timeline-${size}`);
    await exact(ops, "Queue").click();
    await ops.getByRole("heading", { name: "TMS requests" }).waitFor();
    await scan(ops, `desk-queue-${size}`);
    await exact(ops, "Metrics").click();
    await ops.getByText("Returned / dispatched shipments").waitFor();
    await scan(ops, `desk-metrics-${size}`);
    await close(ops);
    const home = await open(size);
    await home.goto(server.origin);
    await home.getByText("API and database connected").waitFor();
    await scan(home, `home-${size}`);
    await home.goto(server.origin + "/inbox/" + server.cases.narrow.id);
    await home.getByRole("link", { name: /Open customer chat/ }).waitFor();
    await scan(home, `inbox-${size}`);
    await close(home);
  }
}

async function check(name, run) {
  const start = Date.now();
  try {
    await run();
    passed.push(name);
    console.log("PASS", name, Date.now() - start + "ms");
  } catch (e) {
    failed.push(name);
    const where = (e.stack ?? "")
      .split("\n")
      .filter((l) => l.includes("journeys.cjs"));
    console.log(
      "FAIL",
      name,
      e.message.slice(0, 500),
      where.slice(0, 2).join(""),
    );
  }
}
async function main() {
  browser = await chromium.launch({ channel: "chrome" });
  console.log("Chrome", browser.version(), "TMS", server.mode);
  const paths = Object.keys(server.cases).filter((n) => n.includes("/"));
  // The outage stops the double for everybody, so it runs on its own.
  if (mock) {
    const shapes = Object.keys(sizes);
    const jobs = paths.map((name, i) => {
      const [lang, action] = name.split("/");
      const size = shapes[(i + Math.floor(i / 5)) % 3];
      return [`${name} ${size}`, () => journey(lang, action, size)];
    });
    jobs.push(
      ["language choice", language],
      ["correction and no", correction],
      ["customer connection loss", connection],
      ["wrong reschedule", () => wrongReschedule("wrong")],
      ["takeover between operators", takeoverRace],
      ["asking for a person", help],
      ["urgent cases first", urgentFirst],
      ["refresh, back and links", place],
      ["unsent text", drafts],
      ["address card and old yes", addressCard],
      ["slot that has passed", expiredSlot],
      ["page fails to load", broken],
      ["times in India", indiaTime],
      ["filters, empty, paging, offline", filters],
      ["personal details stay hidden", personal],
      ["keyboard only", keyboard],
      ["focus is never lost", focusKept],
      ["zoom, landscape and spacing", reflow],
      ["voices, fields and high contrast", senses],
      ["demo chat from the first page", demo],
      ["entry and wrong links", entry],
      ["honest metrics", honestMetrics],
      ["contact and silence agree", contact],
      ["layouts and accessibility", layouts],
    );
    const only = process.env.ONLY && new RegExp(process.env.ONLY);
    const queue = jobs.filter(([n]) => !only || only.test(n));
    await Promise.all(
      Array.from({ length: 4 }, async () => {
        for (let job; (job = queue.shift());) await check(...job);
      }),
    );
    for (const job of [
      ["lost TMS response", lostResponse],
      ["TMS outage", outage],
    ])
      if (!only || only.test(job[0])) await check(...job);
  } else {
    for (const name of paths) {
      const [lang, action] = name.split("/");
      if (action === "opt-out")
        await check("wrong reschedule", () =>
          wrongReschedule("hinglish/reattempt"),
        );
      await check(name, () => journey(lang, action, "phone"));
    }
  }
  await browser.close();
  console.log(
    `${passed.length} passed, ${failed.length} failed, ${scan.count ?? 0} accessibility scans`,
  );
  process.exitCode = failed.length ? 1 : 0;
}
main().catch((e) => {
  console.error(e.message.slice(0, 500));
  process.exit(1);
});
