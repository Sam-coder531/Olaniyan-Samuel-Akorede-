"use client";

import React from "react";

interface EquinoxOrreryProps {
  balanced?: boolean;
  size?: number;
}

export function EquinoxOrrery({
  balanced = true,
  size = 54,
}: EquinoxOrreryProps) {
  const tilt = balanced ? 0 : -8;
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      {/* Celestial orbit rings */}
      <circle
        cx="32"
        cy="32"
        r="29"
        stroke="currentColor"
        strokeOpacity="0.18"
        strokeWidth="1"
        strokeDasharray="2 3"
      />
      <circle
        cx="32"
        cy="32"
        r="22"
        stroke="currentColor"
        strokeOpacity="0.24"
        strokeWidth="1"
      />
      {/* Central axis meridian */}
      <line
        x1="32"
        y1="8"
        x2="32"
        y2="56"
        stroke="currentColor"
        strokeOpacity="0.22"
        strokeWidth="1"
      />
      {/* Balance beam */}
      <g
        style={{
          transform: `rotate(${tilt}deg)`,
          transformOrigin: "32px 32px",
          transition: "transform 0.5s cubic-bezier(0.22, 1, 0.36, 1)",
        }}
      >
        <line
          x1="12"
          y1="32"
          x2="52"
          y2="32"
          stroke="var(--accent)"
          strokeWidth="1.75"
          strokeLinecap="round"
        />
        {/* Left & Right Equilibrium Nodes */}
        <circle cx="14" cy="32" r="4" fill="var(--bg)" stroke="var(--accent)" strokeWidth="1.75" />
        <circle cx="50" cy="32" r="4" fill="var(--accent)" />
        {/* Suspension lines */}
        <line x1="14" y1="36" x2="14" y2="43" stroke="var(--accent)" strokeWidth="1.2" strokeOpacity="0.7" />
        <line x1="50" y1="36" x2="50" y2="43" stroke="var(--accent)" strokeWidth="1.2" strokeOpacity="0.7" />
        <path d="M9 43 H19" stroke="var(--accent)" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M45 43 H55" stroke="var(--accent)" strokeWidth="1.5" strokeLinecap="round" />
      </g>
      {/* Central Fulcrum Star */}
      <circle
        cx="32"
        cy="32"
        r="4.2"
        fill="var(--surface)"
        stroke={balanced ? "var(--emerald)" : "var(--accent)"}
        strokeWidth="1.75"
      />
      <circle
        cx="32"
        cy="32"
        r="1.5"
        fill={balanced ? "var(--emerald)" : "var(--accent)"}
      />
    </svg>
  );
}
