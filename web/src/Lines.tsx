import { voice } from "./words";

/** One message can mix languages, such as a brand name above a Tamil sentence. */
export function Lines({ text, language }: { text: string; language?: string }) {
  const lines = text.split("\n");
  return lines.map((line, i) => (
    <span key={i} lang={voice(line, language)}>
      {line + (i < lines.length - 1 ? "\n" : "")}
    </span>
  ));
}
