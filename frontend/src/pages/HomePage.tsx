// SPDX-License-Identifier: Apache-2.0
import { Link, Navigate } from "react-router";

import { asRoleCode } from "../api";
import { useAuth } from "../auth/AuthProvider";
import { PageLoader, roleHome } from "../auth/guards";
import { BrandLogo } from "../components/Brand";
import { strings } from "../i18n/strings";

function HeroIllustration() {
  return (
    <svg
      className="ls-landing-hero__art"
      viewBox="0 0 560 400"
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient id="ls-hero-bg" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#eaf2ff" />
          <stop offset="100%" stopColor="#f4f8ff" />
        </linearGradient>
        <linearGradient id="ls-hero-accent" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#2f7ce0" stopOpacity="0.28" />
          <stop offset="100%" stopColor="#2f7ce0" stopOpacity="0.02" />
        </linearGradient>
        <linearGradient id="ls-hero-actual" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#1a7f37" stopOpacity="0.18" />
          <stop offset="100%" stopColor="#1a7f37" stopOpacity="0.01" />
        </linearGradient>
      </defs>

      <rect x="0" y="0" width="560" height="400" rx="20" fill="url(#ls-hero-bg)" />
      <rect x="20" y="20" width="520" height="360" rx="14" fill="#ffffff" stroke="#d5dbe1" />

      {/* window chrome */}
      <rect x="20" y="20" width="520" height="40" rx="14" fill="#f4f6f8" />
      <rect x="20" y="46" width="520" height="14" fill="#f4f6f8" />
      <line x1="20" y1="60" x2="540" y2="60" stroke="#d5dbe1" />
      <circle cx="40" cy="40" r="5" fill="#e07a6a" />
      <circle cx="56" cy="40" r="5" fill="#f0c36a" />
      <circle cx="72" cy="40" r="5" fill="#7bc67e" />
      <text x="280" y="44" textAnchor="middle" fontSize="11" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewTitle}</text>

      {/* day headers */}
      {strings.landing.heroPreviewDays.map((day, i) => (
        <text
          key={day}
          x={148 + i * 54}
          y={86}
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
        { y: 112, label: strings.landing.heroPreviewPeople[0] },
        { y: 148, label: strings.landing.heroPreviewPeople[1] },
        { y: 184, label: strings.landing.heroPreviewPeople[2] },
        { y: 220, label: strings.landing.heroPreviewPeople[3] },
      ].map((row) => (
        <g key={row.label}>
          <circle cx="44" cy={row.y - 4} r="10" fill="#e8eef7" stroke="#c7d7ee" />
          <circle cx="44" cy={row.y - 7} r="3.5" fill="#9bb6de" />
          <path d={`M37 ${row.y + 2}c0-4 14-4 14 0`} fill="#9bb6de" />
          <text x="60" y={row.y} fontSize="10" fill="#1b2430" fontFamily="system-ui, -apple-system, sans-serif">
            {row.label}
          </text>
        </g>
      ))}

      {/* grid lines */}
      {[98, 134, 170, 206, 242].map((y) => (
        <line key={y} x1={122} y1={y} x2={522} y2={y} stroke="#eef1f4" />
      ))}
      {[122, 176, 230, 284, 338, 392, 446, 500].map((x) => (
        <line key={x} x1={x} y1={94} x2={x} y2={242} stroke="#eef1f4" />
      ))}

      {/* shift blocks */}
      <rect x="126" y="102" width="98" height="22" rx="5" fill="#dbeafe" stroke="#93baf5" />
      <text x="175" y="117" textAnchor="middle" fontSize="9" fill="#1f5fbf" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftMorning}</text>

      <rect x="342" y="102" width="98" height="22" rx="5" fill="#dbeafe" stroke="#93baf5" />
      <text x="391" y="117" textAnchor="middle" fontSize="9" fill="#1f5fbf" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftMorning}</text>

      <rect x="180" y="138" width="98" height="22" rx="5" fill="#dcf3e3" stroke="#8fd0a6" />
      <text x="229" y="153" textAnchor="middle" fontSize="9" fill="#1a7f37" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftDay}</text>

      <rect x="396" y="138" width="98" height="22" rx="5" fill="#dcf3e3" stroke="#8fd0a6" />
      <text x="445" y="153" textAnchor="middle" fontSize="9" fill="#1a7f37" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftDay}</text>

      <rect x="126" y="174" width="152" height="22" rx="5" fill="#fff1d6" stroke="#f0c36a" />
      <text x="202" y="189" textAnchor="middle" fontSize="9" fill="#a15c07" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftEvening}</text>

      <rect x="342" y="174" width="98" height="22" rx="5" fill="#fff1d6" stroke="#f0c36a" />
      <text x="391" y="189" textAnchor="middle" fontSize="9" fill="#a15c07" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftEvening}</text>

      <rect x="234" y="210" width="98" height="22" rx="5" fill="#e8defc" stroke="#c4b0ef" />
      <text x="283" y="225" textAnchor="middle" fontSize="9" fill="#6b4fb3" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftMid}</text>

      <rect x="450" y="210" width="60" height="22" rx="5" fill="#fde8e6" stroke="#f2b8b1" />
      <text x="480" y="225" textAnchor="middle" fontSize="9" fill="#b42318" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewShiftOpen}</text>

      {/* coverage chart */}
      <text x="40" y="274" fontSize="10" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewCoverage}</text>
      <rect x="40" y="284" width="240" height="72" rx="8" fill="#f8fafc" stroke="#e6ebf1" />
      {/* bars */}
      {[0, 1, 2, 3, 4, 5, 6].map((i) => {
        const heights = [30, 38, 34, 46, 42, 28, 24];
        const h = heights[i];
        return (
          <rect
            key={i}
            x={56 + i * 30}
            y={344 - h}
            width="16"
            height={h}
            rx="3"
            fill="#cfe0f7"
          />
        );
      })}
      {/* coverage line */}
      <path d="M64 330 L94 322 L124 326 L154 308 L184 304 L214 314 L244 318" fill="none" stroke="#1f5fbf" strokeWidth="2" strokeLinecap="round" />
      <path d="M64 330 L94 322 L124 326 L154 308 L184 304 L214 314 L244 318 L244 346 L64 346 Z" fill="url(#ls-hero-accent)" />
      {[ [64,330],[94,322],[124,326],[154,308],[184,304],[214,314],[244,318] ].map(([cx, cy], i) => (
        <circle key={i} cx={cx} cy={cy} r="2.5" fill="#1f5fbf" />
      ))}

      {/* forecast vs actual mini chart */}
      <text x="300" y="274" fontSize="10" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewForecastVsActual}</text>
      <rect x="300" y="284" width="220" height="72" rx="8" fill="#f8fafc" stroke="#e6ebf1" />
      <path d="M316 334 L346 326 L376 320 L406 314 L436 308 L466 302 L496 298" fill="none" stroke="#1f5fbf" strokeWidth="2" strokeLinecap="round" />
      <path d="M316 338 L346 330 L376 316 L406 320 L436 306 L466 308 L496 300" fill="none" stroke="#1a7f37" strokeWidth="2" strokeLinecap="round" strokeDasharray="4 3" />
      <circle cx="340" cy="302" r="3" fill="#1f5fbf" />
      <text x="348" y="305" fontSize="8" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewForecast}</text>
      <circle cx="400" cy="302" r="3" fill="#1a7f37" />
      <text x="408" y="305" fontSize="8" fill="#5b6675" fontFamily="system-ui, -apple-system, sans-serif">{strings.landing.heroPreviewActual}</text>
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

function TrustIcon({ kind }: { kind: "selfHosted" | "offline" | "data" | "openSource" | "noPayroll" | "noTelemetry" }) {
  const common = {
    width: 24,
    height: 24,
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
    case "selfHosted":
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="6" rx="2" />
          <rect x="3" y="14" width="18" height="6" rx="2" />
          <path d="M7 7h.01M7 17h.01" />
        </svg>
      );
    case "offline":
      return (
        <svg {...common}>
          <path d="M2 2l20 20" />
          <path d="M8.5 8.5A6 6 0 0 0 6 18h11a4 4 0 0 0 1-7.874" />
          <path d="M10 5.1A6 6 0 0 1 18 10c.34 0 .67.03 1 .08" />
        </svg>
      );
    case "data":
      return (
        <svg {...common}>
          <path d="M12 3l7 3v5c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
          <path d="M9 12l2 2 4-5" />
        </svg>
      );
    case "openSource":
      return (
        <svg {...common}>
          <path d="M8 9l-3 3 3 3" />
          <path d="M16 9l3 3-3 3" />
          <path d="M13 7l-2 10" />
        </svg>
      );
    case "noPayroll":
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="8" />
          <path d="M8 12h8" />
        </svg>
      );
    case "noTelemetry":
      return (
        <svg {...common}>
          <path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Z" />
          <circle cx="12" cy="12" r="2.5" />
          <path d="M4 4l16 16" />
        </svg>
      );
  }
}

const featureCards = [
  {
    kind: "forecast" as const,
    title: () => strings.home.featureForecastTitle,
    body: () => strings.home.featureForecastBody,
    bullets: () => [strings.home.featureForecastBullet1, strings.home.featureForecastBullet2],
  },
  {
    kind: "schedule" as const,
    title: () => strings.home.featureScheduleTitle,
    body: () => strings.home.featureScheduleBody,
    bullets: () => [strings.home.featureScheduleBullet1, strings.home.featureScheduleBullet2],
  },
  {
    kind: "ess" as const,
    title: () => strings.home.featureEssTitle,
    body: () => strings.home.featureEssBody,
    bullets: () => [strings.home.featureEssBullet1, strings.home.featureEssBullet2],
  },
  {
    kind: "reports" as const,
    title: () => strings.home.featureReportsTitle,
    body: () => strings.home.featureReportsBody,
    bullets: () => [strings.home.featureReportsBullet1, strings.home.featureReportsBullet2],
  },
  {
    kind: "import" as const,
    title: () => strings.home.featureImportTitle,
    body: () => strings.home.featureImportBody,
    bullets: () => [strings.home.featureImportBullet1, strings.home.featureImportBullet2],
  },
  {
    kind: "admin" as const,
    title: () => strings.home.featureAdminTitle,
    body: () => strings.home.featureAdminBody,
    bullets: () => [strings.home.featureAdminBullet1, strings.home.featureAdminBullet2],
  },
];

const trustCards = [
  { kind: "selfHosted" as const, title: () => strings.landing.trustSelfHostedTitle, body: () => strings.landing.trustSelfHostedBody },
  { kind: "openSource" as const, title: () => strings.landing.trustOpenSourceTitle, body: () => strings.landing.trustOpenSourceBody },
  { kind: "noTelemetry" as const, title: () => strings.landing.trustNoTelemetryTitle, body: () => strings.landing.trustNoTelemetryBody },
  { kind: "data" as const, title: () => strings.landing.trustDataTitle, body: () => strings.landing.trustDataBody },
  { kind: "noPayroll" as const, title: () => strings.landing.trustNoPayrollTitle, body: () => strings.landing.trustNoPayrollBody },
];

const stats = [
  { value: () => strings.landing.statStaffValue, label: () => strings.landing.statStaffLabel },
  { value: () => strings.landing.statInstallValue, label: () => strings.landing.statInstallLabel },
  { value: () => strings.landing.statRolesValue, label: () => strings.landing.statRolesLabel },
  { value: () => strings.landing.statOpenSourceValue, label: () => strings.landing.statOpenSourceLabel },
];

const howSteps = [
  { number: () => strings.landing.howStep1Number, title: () => strings.landing.howStep1Title, body: () => strings.landing.howStep1Body },
  { number: () => strings.landing.howStep2Number, title: () => strings.landing.howStep2Title, body: () => strings.landing.howStep2Body },
  { number: () => strings.landing.howStep3Number, title: () => strings.landing.howStep3Title, body: () => strings.landing.howStep3Body },
];

const faqItems = [
  { q: () => strings.landing.faq1Q, a: () => strings.landing.faq1A },
  { q: () => strings.landing.faq2Q, a: () => strings.landing.faq2A },
  { q: () => strings.landing.faq3Q, a: () => strings.landing.faq3A },
  { q: () => strings.landing.faq4Q, a: () => strings.landing.faq4A },
  { q: () => strings.landing.faq5Q, a: () => strings.landing.faq5A },
];

const heroProofPoints = [
  () => strings.landing.heroProofSelfHosted,
  () => strings.landing.heroProofNoTelemetry,
  () => strings.landing.heroProofDocker,
];

export function HomePage() {
  const { user, status } = useAuth();

  if (status === "loading") {
    return <PageLoader />;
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
            <BrandLogo tone="light" className="ls-landing-brand__logo" />
          </Link>

          <nav className="ls-landing-nav__links" aria-label={strings.app.name}>
            <a className="ls-landing-nav__link" href="#features">
              {strings.landing.navFeatures}
            </a>
            <a className="ls-landing-nav__link" href="#how-it-works">
              {strings.landing.navHowItWorks}
            </a>
            <a className="ls-landing-nav__link" href="#trust">
              {strings.landing.navTrust}
            </a>
            <a className="ls-landing-nav__link" href="#faq">
              {strings.landing.navFaq}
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
              <div className="ls-landing-hero__eyebrow-row">
                <p className="ls-landing-eyebrow">{strings.landing.heroEyebrow}</p>
                <p className="ls-landing-prealpha" aria-label={strings.landing.preAlphaBadge}>
                  <span className="ls-landing-prealpha__dot" aria-hidden="true" />
                  <span className="ls-landing-prealpha__label">{strings.landing.preAlphaBadge}</span>
                  <span className="ls-landing-prealpha__detail">{strings.landing.preAlphaBadgeDetail}</span>
                </p>
              </div>
              <h1 className="ls-landing-hero__title" id="landing-hero-title">
                {strings.home.headline}
              </h1>
              <p className="ls-landing-hero__lead">{strings.home.intro}</p>
              <div className="ls-landing-hero__ctas">
                <Link className="ls-button ls-landing-button--lg" to="/signup">
                  {strings.landing.heroPrimaryCta}
                </Link>
                <a
                  className="ls-button ls-button--secondary ls-landing-button--lg"
                  href="https://github.com/srinunaidu/LibreSchedule"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {strings.landing.heroSourceCta}
                </a>
              </div>
              <ul className="ls-landing-hero__proofs" aria-label={strings.landing.trustLabel}>
                {heroProofPoints.map((point) => (
                  <li key={point()} className="ls-landing-hero__proof">
                    <span className="ls-landing-hero__proof-icon" aria-hidden="true">
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                        <path d="M20 6 9 17l-5-5" />
                      </svg>
                    </span>
                    <span>{point()}</span>
                  </li>
                ))}
              </ul>
              <p className="ls-landing-hero__note">{strings.landing.heroNote}</p>
            </div>
            <div className="ls-landing-hero__visual">
              <div className="ls-landing-hero__visual-frame">
                <div className="ls-landing-hero__visual-top">
                  <span className="ls-landing-hero__visual-pill">{strings.app.name}</span>
                  <span className="ls-landing-hero__visual-pill ls-landing-hero__visual-pill--muted">
                    {strings.landing.trustSelfHostedTitle}
                  </span>
                </div>
                <HeroIllustration />
              </div>
            </div>
          </div>
        </section>

        <section className="ls-landing-stats" aria-label={strings.landing.statsLabel}>
          <div className="ls-landing-stats__inner">
            {stats.map((stat) => (
              <div className="ls-landing-stat" key={stat.label()}>
                <p className="ls-landing-stat__value">{stat.value()}</p>
                <p className="ls-landing-stat__label">{stat.label()}</p>
              </div>
            ))}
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
                  <ul className="ls-landing-feature__bullets">
                    {feature.bullets().map((bullet) => (
                      <li key={bullet} className="ls-landing-feature__bullet">
                        <span className="ls-landing-feature__bullet-mark" aria-hidden="true">
                          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                            <path d="M20 6 9 17l-5-5" />
                          </svg>
                        </span>
                        <span>{bullet}</span>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="ls-landing-section ls-landing-section--alt" id="trust" aria-labelledby="trust-title">
          <div className="ls-landing-section__inner">
            <div className="ls-landing-section__header">
              <p className="ls-landing-eyebrow">{strings.landing.trustEyebrow}</p>
              <h2 className="ls-landing-section__title" id="trust-title">
                {strings.landing.trustTitle}
              </h2>
              <p className="ls-landing-section__lead">{strings.landing.trustLead}</p>
            </div>
            <div className="ls-landing-trust-grid">
              {trustCards.map((card) => (
                <article className="ls-landing-trust-card" key={card.kind}>
                  <div className="ls-landing-trust-card__icon">
                    <TrustIcon kind={card.kind} />
                  </div>
                  <h3 className="ls-landing-trust-card__title">{card.title()}</h3>
                  <p className="ls-landing-trust-card__body">{card.body()}</p>
                </article>
              ))}
            </div>
            <ul className="ls-landing-trust__list ls-landing-trust__list--section" aria-label={strings.landing.trustLabel}>
              {[
                strings.home.trustSelfHosted,
                strings.home.trustOpenSource,
                strings.home.trustSingleTenant,
                strings.home.trustData,
                strings.home.trustNoPayroll,
                strings.home.trustNoTelemetry,
              ].map((item) => (
                <li key={item} className="ls-landing-pill">
                  <span className="ls-landing-pill__dot" aria-hidden="true" />
                  {item}
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className="ls-landing-section" id="how-it-works" aria-labelledby="how-title">
          <div className="ls-landing-section__inner">
            <div className="ls-landing-section__header">
              <p className="ls-landing-eyebrow">{strings.landing.howEyebrow}</p>
              <h2 className="ls-landing-section__title" id="how-title">
                {strings.landing.howTitle}
              </h2>
              <p className="ls-landing-section__lead">{strings.landing.howLead}</p>
            </div>
            <ol className="ls-landing-steps">
              {howSteps.map((step, index) => (
                <li className="ls-landing-step" key={step.number()}>
                  <div className="ls-landing-step__marker" aria-hidden="true">
                    <span className="ls-landing-step__number">{step.number()}</span>
                    {index < howSteps.length - 1 && <span className="ls-landing-step__line" />}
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

        <section className="ls-landing-section ls-landing-section--alt" id="faq" aria-labelledby="faq-title">
          <div className="ls-landing-section__inner">
            <div className="ls-landing-section__header">
              <p className="ls-landing-eyebrow">{strings.landing.faqEyebrow}</p>
              <h2 className="ls-landing-section__title" id="faq-title">
                {strings.landing.faqTitle}
              </h2>
              <p className="ls-landing-section__lead">{strings.landing.faqLead}</p>
            </div>
            <div className="ls-landing-faq">
              {faqItems.map((item) => (
                <details className="ls-landing-faq__item" key={item.q()}>
                  <summary className="ls-landing-faq__question">
                    <span>{item.q()}</span>
                    <span className="ls-landing-faq__chevron" aria-hidden="true">
                      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
                        <path d="M6 9l6 6 6-6" />
                      </svg>
                    </span>
                  </summary>
                  <div className="ls-landing-faq__answer">
                    <p>{item.a()}</p>
                  </div>
                </details>
              ))}
            </div>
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
              <Link className="ls-button ls-button--secondary ls-landing-button--lg" to="/signin">
                {strings.landing.ctaSecondary}
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="ls-landing-footer">
        <div className="ls-landing-footer__inner">
          <div className="ls-landing-footer__brand">
            <BrandLogo tone="light" className="ls-landing-footer__logo" />
            <span className="ls-landing-footer__sep" aria-hidden="true">
              {"·"}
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
              <a
                className="ls-landing-footer__link"
                href="https://github.com/srinunaidu/LibreSchedule/tree/main/docs"
                target="_blank"
                rel="noopener noreferrer"
              >
                {strings.landing.footerDocs}
              </a>
            </li>
            <li>
              <a
                className="ls-landing-footer__link"
                href="https://discord.gg/mjJUwZjWEw"
                target="_blank"
                rel="noopener noreferrer"
              >
                {strings.landing.footerCommunity}
              </a>
            </li>
          </ul>
          <p className="ls-landing-footer__note">{strings.landing.footerNote}</p>
        </div>
      </footer>
    </div>
  );
}
