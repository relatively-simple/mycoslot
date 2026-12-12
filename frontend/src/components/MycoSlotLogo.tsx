import React, { useId } from 'react';

interface LogoProps {
  size?: number;
  className?: string;
}

export const MycoSlotLogo: React.FC<LogoProps> = ({ size = 34, className = '' }) => {
  const uid = useId().replace(/:/g, '');
  const bgId = `myco-bg-${uid}`;
  const strokeId = `myco-stroke-${uid}`;
  const coreId = `myco-core-${uid}`;

  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-label="MycoSlot logo"
      className={`shrink-0 ${className}`}
    >
      <defs>
        <linearGradient id={bgId} x1="2" y1="2" x2="38" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#064e3b" />
          <stop offset="55%" stopColor="#022c22" />
          <stop offset="100%" stopColor="#082f49" />
        </linearGradient>
        <linearGradient id={strokeId} x1="7" y1="6" x2="33" y2="34" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#34d399" />
          <stop offset="55%" stopColor="#10b981" />
          <stop offset="100%" stopColor="#22d3ee" />
        </linearGradient>
        <linearGradient id={coreId} x1="15" y1="15" x2="25" y2="25" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#a7f3d0" />
          <stop offset="100%" stopColor="#22d3ee" />
        </linearGradient>
      </defs>

      {/* Rounded emblem badge */}
      <rect
        x="1.5"
        y="1.5"
        width="37"
        height="37"
        rx="10"
        fill={`url(#${bgId})`}
        stroke={`url(#${strokeId})`}
        strokeWidth="1.4"
      />

      {/* Isometric warehouse cube */}
      <path
        d="M20 7.2L30.8 13.4V26.6L20 32.8L9.2 26.6V13.4L20 7.2Z"
        fill="#10b981"
        fillOpacity="0.1"
        stroke={`url(#${strokeId})`}
        strokeWidth="1.7"
        strokeLinejoin="round"
      />

      {/* Isometric rack axes & mycelium channels */}
      <path
        d="M20 20L9.2 13.4M20 20L30.8 13.4M20 20V32.8"
        stroke={`url(#${strokeId})`}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeOpacity="0.9"
      />

      {/* Secondary mycelium routing filaments */}
      <path
        d="M14.6 16.7L20 12.6L25.4 16.7"
        stroke="#6ee7b7"
        strokeWidth="1.15"
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeOpacity="0.72"
      />

      {/* Bay corner routing nodes */}
      <circle cx="20" cy="7.2" r="2.05" fill="#34d399" />
      <circle cx="9.2" cy="13.4" r="1.85" fill="#34d399" />
      <circle cx="30.8" cy="13.4" r="1.85" fill="#22d3ee" />
      <circle cx="9.2" cy="26.6" r="1.75" fill="#10b981" />
      <circle cx="30.8" cy="26.6" r="1.75" fill="#22d3ee" />
      <circle cx="20" cy="32.8" r="2.05" fill="#22d3ee" />

      {/* Central mycelium core hub */}
      <circle cx="20" cy="20" r="3.4" fill={`url(#${coreId})`} />
      <circle cx="20" cy="20" r="1.35" fill="#022c22" />
    </svg>
  );
};
