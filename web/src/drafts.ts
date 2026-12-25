/**
 * Text that is not sent yet. The submission ID stays with it, so a retry cannot
 * repeat the message. `after` is the last message on screen when it was first sent.
 */
export type Draft = { text: string; submission: string; after?: number };

const memory = new Map<string, Draft>();
const name = (url: string) => "draft:" + url;

/** A customer's draft survives a refresh, in this tab only. A desk draft does not. */
export function load(url: string, persist: boolean): Draft | undefined {
  const known = memory.get(url);
  if (known || !persist) return known;
  try {
    const saved = JSON.parse(sessionStorage.getItem(name(url)) ?? "null");
    if (typeof saved?.text === "string" && typeof saved.submission === "string")
      return saved;
  } catch {
    // Storage is blocked or damaged. Start with an empty box.
  }
}
export function save(url: string, draft: Draft, persist: boolean) {
  if (draft.text) memory.set(url, draft);
  else memory.delete(url);
  if (!persist) return;
  try {
    if (draft.text) sessionStorage.setItem(name(url), JSON.stringify(draft));
    else sessionStorage.removeItem(name(url));
  } catch {
    // Storage is blocked or full. The draft still lives until a refresh.
  }
}
export const current = (url: string) => memory.get(url);
