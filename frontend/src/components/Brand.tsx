// SPDX-License-Identifier: Apache-2.0
import { Link } from "react-router";

import { strings } from "../i18n/strings";

type Tone = "light" | "dark";

interface BrandProps {
  /** `light` renders the dark-ink logo for light surfaces, `dark` the white logo for dark surfaces. */
  tone?: Tone;
  className?: string;
}

/** Full OpenSchedule logo (icon + wordmark). */
export function BrandLogo({ tone = "light", className }: BrandProps) {
  return (
    <img
      className={className ? `ls-brand-img ${className}` : "ls-brand-img"}
      src={tone === "dark" ? "/brand/openschedule-logo-light.png" : "/brand/openschedule-logo-dark.png"}
      alt={strings.app.name}
      draggable={false}
    />
  );
}

/** OpenSchedule icon mark only. */
export function BrandMark({ tone = "light", className }: BrandProps) {
  return (
    <img
      className={className ? `ls-brand-img ${className}` : "ls-brand-img"}
      src={tone === "dark" ? "/brand/openschedule-icon-light.png" : "/brand/openschedule-icon-dark.png"}
      alt={strings.app.name}
      draggable={false}
    />
  );
}

/** Linked full logo for navigation on public and auth surfaces. */
export function BrandLink({
  tone = "light",
  className,
  to = "/",
}: BrandProps & { to?: string }) {
  return (
    <Link
      className={className ? `ls-brand-link ${className}` : "ls-brand-link"}
      to={to}
      aria-label={strings.app.name}
    >
      <BrandLogo tone={tone} />
    </Link>
  );
}
