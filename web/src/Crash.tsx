import { Component, type ReactNode } from "react";
import { Logo } from "./Logo";
import { tags, words } from "./words";

/** One broken screen must not leave a blank page. Says only what is certain. */
export class Crash extends Component<
  { children: ReactNode },
  { broken: boolean }
> {
  state = { broken: false };
  static getDerivedStateFromError() {
    return { broken: true };
  }
  render() {
    if (!this.state.broken) return this.props.children;
    // The chat sets the page language, so the customer reads this in their own.
    const lang = document.documentElement.lang;
    const code = Object.keys(tags).find((l) => tags[l] === lang) ?? "en";
    return (
      <div className="missing" role="alert">
        <Logo />
        <h1>{words[code].broken}</h1>
        <button autoFocus className="primary" onClick={() => location.reload()}>
          {words[code].retry}
        </button>
      </div>
    );
  }
}
