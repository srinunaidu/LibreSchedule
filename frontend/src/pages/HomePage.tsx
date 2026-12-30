// SPDX-License-Identifier: Apache-2.0
import { Link, Navigate } from "react-router";

import { asRoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { roleHome } from "../auth/guards";
import { strings } from "../i18n/strings";

function HeroIllustration() {
  return (
    <svg
      className="ls-landing-hero__art"
      viewBox="0 0 480 360"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id="ls-hero-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#eaf2ff" />
          <stop offset="100%" stopColor="#f4f8ff" />
        </linearGradient>
        <linearGradient id="ls-hero-accent" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#2f7ce0" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#2f7ce0" stopOpacity="0.02" />
        </linearGradient>
      </defs>

      {/* background panel */}
      <rect x="0" y="0" width="480" height="360" rx="20" fill="url(#ls-hero-bg)" />
      <rect x="24" y="28" width="432" height="304" rx="14" fill="#ffffff" stroke="#d5dbe1" />

      {/* window chrome */}
      <rect x="24" y="28" width="432" height="40" rx="14" fill="#f4f6f8" />
      <rect x="24" y="54" width="432" height="14" fill="#f4f6f8" />
      <line x1="24" y1="68" x2="456" y2="68" stroke="#d5dbe1" />
      <circle cx="44" cy="48" r="5" fill="#e07a6a" />
      <circle cx="60" cy="48" r="5" fill="#f0c36a" />
      <circle cx="76" cy="48" r="5" fill="#7bc67e" />
      <text x="240" y="52" textAnchor="middle" fontSize="11" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{"Weekly schedule"}</text>

      {/* day headers */}
      {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day, i) => (
        <text
          key={day}
          x={118 + i * 46}
          y={92}
          textAnchor="middle"
          fontSize="10"
          fill="#5b6675"
          fontFamily="system-ui, -apple-system, sans-serif"
        >
          {day}
        </text>
      ))}

      {/* row labels (people) */}
      {[
        { y: 118, label: "A. Lee" },
        { y: 154, label: "M. Patel" },
        { y: 190, label: "J. Kim" },
        { y: 226, label: "S. Rivera" },
      ].map((row) => (
        <g key={row.label}>
          <circle cx="52" cy={row.y - 4} r="10" fill="#e8eef7" stroke="#c7d7ee" />
          <circle cx="52" cy={row.y - 7} r="3.5" fill="#9bb6de" />
          <path d={`M45 ${row.y + 2}c0-4 14-4 14 0`} fill="#9bb6de" />
          <text x="68" y={row.y} fontSize="10" fill="#1b2430" fontFamily="system-ui, -apple-system, sans-serif">
            {row.label}
          </text>
        </g>
      ))}

      {/* grid lines */}
      {[104, 140, 176, 212, 248].map((y) => (
        <line key={y} x1="96" y1={y} x2="442" y2={y} stroke="#eef1f4" />
      ))}
      {[96, 142, 188, 234, 280, 326, 372, 418].map((x) => (
        <line key={x} x1={x} y1="100" x2={x} y2="248" stroke="#eef1f4" />
      ))}

      {/* shift blocks */}
      <rect x="100" y="108" width="82" height="22" rx="5" fill="#dbeafe" stroke="#93baf5" />
      <text x="141" y="123" textAnchor="middle" fontSize="9" fill="#1f5fbf" fontFamily="system-ui, -apple-system, sans-serif">{"06:00–14:00"}</text>

      <rect x="284" y="108" width="82" height="22" rx="5" fill="#dbeafe" stroke="#93baf5" />
      <text x="325" y="123" textAnchor="middle" fontSize="9" fill="#1f5fbf" fontFamily="system-ui, -apple-system, sans-serif">{"06:00–14:00"}</text>

      <rect x="146" y="144" width="82" height="22" rx="5" fill="#dcf3e3" stroke="#8fd0a6" />
      <text x="187" y="159" textAnchor="middle" fontSize="9" fill="#1a7f37" fontFamily="system-ui, -apple-system, sans-serif">{"09:00–17:00"}</text>

      <rect x="330" y="144" width="82" height="22" rx="5" fill="#dcf3e3" stroke="#8fd0a6" />
      <text x="371" y="159" textAnchor="middle" fontSize="9" fill="#1a7f37" fontFamily="system-ui, -apple-system, sans-serif">{"09:00–17:00"}</text>

      <rect x="100" y="180" width="128" height="22" rx="5" fill="#fff1d6" stroke="#f0c36a" />
      <text x="164" y="195" textAnchor="middle" fontSize="9" fill="#a15c07" fontFamily="system-ui, -apple-system, sans-serif">{"14:00–22:00"}</text>

      <rect x="284" y="180" width="82" height="22" rx="5" fill="#fff1d6" stroke="#f0c36a" />
      <text x="325" y="195" textAnchor="middle" fontSize="9" fill="#a15c07" fontFamily="system-ui, -apple-system, sans-serif">{"14:00–22:00"}</text>

      <rect x="192" y="216" width="82" height="22" rx="5" fill="#e8defc" stroke="#c4b0ef" />
      <text x="233" y="231" textAnchor="middle" fontSize="9" fill="#6b4fb3" fontFamily="system-ui, -apple-system, sans-serif">{"10:00–18:00"}</text>

      <rect x="376" y="216" width="56" height="22" rx="5" fill="#fde8e6" stroke="#f2b8b1" />
      <text x="404" y="231" textAnchor="middle" fontSize="9" fill="#b42318" fontFamily="system-ui, -apple-system, sans-serif">{"Open"}</text>

      {/* coverage chart */}
      <text x="44" y="276" fontSize="10" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{"Coverage"}</text>
      <rect x="44" y="286" width="200" height="36" rx="6" fill="#f8fafc" stroke="#e6ebf1" />
      <path d="M52 314 L72 308 L92 312 L112 300 L132 296 L152 292 L172 298 L192 288 L212 290 L232 286" fill="none" stroke="#1f5fbf" strokeWidth="2" strokeLinecap="round" />
      <path d="M52 314 L72 308 L92 312 L112 300 L132 296 L152 292 L172 298 L192 288 L212 290 L232 286 L232 318 L52 318 Z" fill="url(#ls-hero-accent)" />
      {[[52,314],[72,308],[92,312],[112,300],[132,296],[152,292],[172,298],[192,288],[212,290],[232,286]].map(([cx, cy], i) => (
        <circle key={i} cx={cx} cy={cy} r="2.5" fill="#1f5fbf" />
      ))}

      {/* small stat card */}
      <rect x="264" y="278" width="172" height="44" rx="8" fill="#f8fafc" stroke="#e6ebf1" />
      <circle cx="286" cy="300" r="14" fill="#e6f4ea" />
      <path d="M280 300 l4 4 8-9" fill="none" stroke="#1a7f37" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
      <text x="308" y="296" fontSize="10" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{"Coverage on track"}</text>
      <text x="308" y="312" fontSize="14" fontWeight="600" fill="#1b2430" fontFamily="system-ui, -apple-system, sans-serif">{"98%"}</text>
    </svg>
  );
}
function FeatureIcon({ kind }: { kind: "forecast" | "schedule" | "ess" | "reports" | "import" | "admin" }) {
  const common = {
    width: 28,
    height: 28,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
    focusable: "false" as const,
  };
  switch (kind) {
    case "forecast":
      return (
        <svg {...common}>
          <path d="M4 19h16" />
          <path d="M6 16l4-5 3 3 5-8" />
          <path d="M14 6h4v4" />
        </svg>
      );
    case "schedule":
      return (
        <svg {...common}>
          <rect x="3" y="5" width="18" height="16" rx="2" />
          <path d="M16 3v4M8 3v4M3 10h18" />
          <path d="M8 14h3v3H8z" fill="currentColor" stroke="none" opacity="0.25" />
          <rect x="8" y="14" width="3" height="3" rx="0.5" />
        </svg>
      );
    case "ess":
      return (
        <svg {...common}>
          <path d="M16 21v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1" />
          <circle cx="9" cy="7" r="3.5" />
          <path d="M20 8v6M17 11h6" />
        </svg>
      );
    case "reports":
      return (
        <svg {...common}>
          <path d="M4 20V10" />
          <path d="M10 20V4" />
          <path d="M16 20v-7" />
          <path d="M22 20v-11" />
        </svg>
      );
    case "import":
      return (
        <svg {...common}>
          <path d="M12 3v12" />
          <path d="M7 11l5 5 5-5" />
          <path d="M5 21h14" />
        </svg>
      );
    case "admin":
      return (
        <svg {...common}>
          <path d="M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
          <path d="M9 12l2 2 4-5" />
        </svg>
      );
  }
}

const featureCards = [
  {
    kind: "forecast" as const,
    title: () => strings.home.featureForecastTitle,
    body: () => strings.home.featureForecastBody,
  },
  {
    kind: "schedule" as const,
    title: () => strings.home.featureScheduleTitle,
    body: () => strings.home.featureScheduleBody,
  },
  {
    kind: "ess" as const,
    title: () => strings.home.featureEssTitle,
    body: () => strings.home.featureEssBody,
  },
  {
    kind: "reports" as const,
    title: () => strings.home.featureReportsTitle,
    body: () => strings.home.featureReportsBody,
  },
  {
    kind: "import" as const,
    title: () => strings.home.featureImportTitle,
    body: () => strings.home.featureImportBody,
  },
  {
    kind: "admin" as const,
    title: () => strings.home.featureAdminTitle,
    body: () => strings.home.featureAdminBody,
  },
];

const howSteps = [
  {
    number: "1",
    title: () => strings.landing.howStep1Title,
    body: () => strings.landing.howStep1Body,
  },
  {
    number: "2",
    title: () => strings.landing.howStep2Title,
    body: () => strings.landing.howStep2Body,
  },
  {
    number: "3",
    title: () => strings.landing.howStep3Title,
    body: () => strings.landing.howStep3Body,
  },
];

export function HomePage() {
  const { user, status } = useAuth();

  if (status === "loading") {
    return (
      <div className="ls-shell-loader" role="status">
        <span className="ls-visually-hidden">{strings.common.loading}</span>
      </div>
    );
  }

  if (user) {
    return <Navigate to={roleHome(asRoleCode(user.role_code))} replace />;
  }

  return (
    <div className="ls-landing">
      <a className="ls-skip-link" href="#main-content">
        {strings.common.skipToContent}
      </a>

      <header className="ls-landing-nav">
        <div className="ls-landing-nav__inner">
          <Link className="ls-landing-brand" to="/" aria-label={strings.app.name}>
            <span className="ls-landing-brand__mark" aria-hidden="true">
              <svg width="28" height="28" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
                <rect x="3" y="4" width="18" height="17" rx="3" fill="#1f5fbf" />
                <path d="M8 2v4M16 2v4M3 9h18" stroke="#ffffff" strokeWidth="1.5" strokeLinecap="round" />
                <rect x="7" y="12" width="3" height="3" rx="0.7" fill="#ffffff" opacity="0.9" />
                <rect x="12" y="12" width="5" height="3" rx="0.7" fill="#ffffff" opacity="0.55" />
                <rect x="7" y="16.5" width="5" height="1.5" rx="0.7" fill="#ffffff" opacity="0.55" />
              </svg>
            </span>
            <span className="ls-landing-brand__text">
              <span className="ls-landing-brand__name">{strings.app.name}</span>
              <span className="ls-landing-brand__tagline">{strings.app.tagline}</span>
            </span>
          </Link>

          <nav className="ls-landing-nav__links" aria-label={strings.app.name}>
            <a className="ls-landing-nav__link" href="#features">
              {strings.landing.navFeatures}
            </a>
            <a className="ls-landing-nav__link" href="#how-it-works">
              {strings.landing.navHowItWorks}
            </a>
          </nav>

          <div className="ls-landing-nav__actions">
            <Link className="ls-button ls-button--secondary ls-button--sm" to="/signin">
              {strings.landing.navSignIn}
            </Link>
            <Link className="ls-button ls-button--sm" to="/signup">
              {strings.landing.navRequestAccess}
            </Link>
          </div>
        </div>
      </header>

      <main id="main-content">
        <section className="ls-landing-hero" aria-labelledby="landing-hero-title">
          <div className="ls-landing-hero__inner">
            <div className="ls-landing-hero__copy">
              <p className="ls-landing-eyebrow">{strings.landing.heroEyebrow}</p>
              <h1 className="ls-landing-hero__title" id="landing-hero-title">
                {strings.home.headline}
              </h1>
              <p className="ls-landing-hero__lead">{strings.home.intro}</p>
              <div className="ls-landing-hero__ctas">
                <Link className="ls-button ls-landing-button--lg" to="/signup">
                  {strings.landing.heroPrimaryCta}
                </Link>
                <Link className="ls-button ls-button--secondary ls-landing-button--lg" to="/signin">
                  {strings.landing.heroSecondaryCta}
                </Link>
              </div>
              <p className="ls-landing-hero__note">{strings.home.trustData}</p>
            </div>
            <div className="ls-landing-hero__visual">
              <HeroIllustration />
            </div>
          </div>
        </section>

        <section className="ls-landing-trust" aria-label={strings.landing.trustLabel}>
          <div className="ls-landing-trust__inner">
            <ul className="ls-landing-trust__list">
              {[
                strings.home.trustSelfHosted,
                strings.home.trustOpenSource,
                strings.home.trustSingleTenant,
                strings.home.trustData,
                strings.home.trustNoPayroll,
              ].map((item) => (
                <li key={item} className="ls-landing-pill">
                  <span className="ls-landing-pill__dot" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="ls-landing-section" id="features" aria-labelledby="features-title">
          <div className="ls-landing-section__inner">
            <div className="ls-landing-section__header">
              <p className="ls-landing-eyebrow">{strings.landing.featuresEyebrow}</p>
              <h2 className="ls-landing-section__title" id="features-title">
                {strings.landing.featuresTitle}
              </h2>
              <p className="ls-landing-section__lead">{strings.landing.featuresLead}</p>
            </div>
            <div className="ls-landing-features">
              {featureCards.map((feature) => (
                <article className="ls-landing-feature" key={feature.kind}>
                  <div className="ls-landing-feature__icon">
                    <FeatureIcon kind={feature.kind} />
                  </div>
                  <h3 className="ls-landing-feature__title">{feature.title()}</h3>
                  <p className="ls-landing-feature__body">{feature.body()}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section
          className="ls-landing-section ls-landing-section--alt"
          id="how-it-works"
          aria-labelledby="how-title"
        >
          <div className="ls-landing-section__inner">
            <div className="ls-landing-section__header">
              <p className="ls-landing-eyebrow">{strings.landing.howEyebrow}</p>
              <h2 className="ls-landing-section__title" id="how-title">
                {strings.landing.howTitle}
              </h2>
              <p className="ls-landing-section__lead">{strings.landing.howLead}</p>
            </div>
            <ol className="ls-landing-steps">
              {howSteps.map((step) => (
                <li className="ls-landing-step" key={step.number}>
                  <div className="ls-landing-step__number" aria-hidden="true">
                    {step.number}
                  </div>
                  <div className="ls-landing-step__content">
                    <h3 className="ls-landing-step__title">{step.title()}</h3>
                    <p className="ls-landing-step__body">{step.body()}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="ls-landing-cta-band" aria-labelledby="cta-title">
          <div className="ls-landing-cta-band__inner">
            <div>
              <h2 className="ls-landing-cta-band__title" id="cta-title">
                {strings.landing.ctaTitle}
              </h2>
              <p className="ls-landing-cta-band__body">{strings.landing.ctaBody}</p>
            </div>
            <div className="ls-landing-cta-band__actions">
              <Link className="ls-button ls-landing-button--lg" to="/signup">
                {strings.landing.ctaPrimary}
              </Link>
              <Link
                className="ls-button ls-button--secondary ls-landing-button--lg"
                to="/signin"
              >
                {strings.landing.ctaSecondary}
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="ls-landing-footer">
        <div className="ls-landing-footer__inner">
          <div className="ls-landing-footer__brand">
            <span className="ls-landing-footer__name">{strings.app.name}</span>
            <span className="ls-landing-footer__sep" aria-hidden="true">
              ·
            </span>
            <span className="ls-landing-footer__license">{strings.landing.footerLicense}</span>
          </div>
          <p className="ls-landing-footer__tagline">{strings.landing.footerTagline}</p>
          <ul className="ls-landing-footer__links">
            <li>
              <a
                className="ls-landing-footer__link"
                href="https://github.com/srinunaidu/LibreSchedule"
                target="_blank"
                rel="noopener noreferrer"
              >
                {strings.landing.footerSource}
              </a>
            </li>
            <li>
              <span className="ls-landing-footer__note">{strings.landing.footerDocs}</span>
            </li>
          </ul>
          <p className="ls-landing-footer__note">{strings.landing.footerNote}</p>
        </div>
      </footer>
    </div>
  );
}
