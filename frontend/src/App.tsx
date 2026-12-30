// SPDX-License-Identifier: Apache-2.0
/**
 * B01 placeholder landing card.
 *
 * TODO(B03): replace with the real application shell and sign-in flow
 * (sidebar, top bar, user menu, role-based navigation, generated API client).
 * TODO(B03): load the version from the API instead of this static placeholder.
 */
export const APP_NAME = "LibreSchedule";
export const APP_TAGLINE = "Self-hosted workforce scheduling — pre-alpha";
export const APP_VERSION_PLACEHOLDER = "0.1.0-dev";

export function App() {
  return (
    <main className="ls-page">
      <section className="ls-card" aria-labelledby="ls-title">
        <h1 id="ls-title" className="ls-title">
          {APP_NAME}
        </h1>
        <p className="ls-subtitle">{APP_TAGLINE}</p>
        <p className="ls-meta">
          Version <span className="ls-mono">{APP_VERSION_PLACEHOLDER}</span>
        </p>
      </section>
    </main>
  );
}
