import { base } from "./api";

/**
 * Text that is not sent yet. The submission ID stays with it, so a retry cannot
 * repeat the message. `after` is the last message on screen when it was first sent.
 */
export type Draft = { text: string; submission: string; after?: number };

const memory = new Map<string, Draft>();
const name = (url: string) => "draft:" + url;

/** A draft survives a refresh, in this tab only. */
export function load(url: string): Draft | undefined {
  const known = memory.get(url);
  if (known) return known;
  try {
    const saved = JSON.parse(sessionStorage.getItem(name(url)) ?? "null");
    if (typeof saved?.text === "string" && typeof saved.submission === "string")
      return saved;
  } catch {
    // Storage is blocked or damaged. Start with an empty box.
  }
}
export function save(url: string, draft: Draft) {
  if (draft.text) memory.set(url, draft);
  else memory.delete(url);
  try {
    if (draft.text) sessionStorage.setItem(name(url), JSON.stringify(draft));
    else sessionStorage.removeItem(name(url));
  } catch {
    // Storage is blocked or full. The draft still lives until a refresh.
  }
}
export const current = (url: string) => memory.get(url);

const desk = name(base);
const author = "draft-author";
/** A desk draft belongs to whoever wrote it. Nobody else may find it in this tab. */
export function dropDesk() {
  for (const key of Object.keys(sessionStorage))
    if (key.startsWith(desk) || key === author) sessionStorage.removeItem(key);
}
export function signedIn(operator: string) {
  if (sessionStorage.getItem(author) !== operator) dropDesk();
  sessionStorage.setItem(author, operator);
}
