/** GENVA brand: the mark (an open "G" closing into a verification tick) and the wordmark. */
export function GenvaMark({ size = 28 }) {
  return (
    <svg className="genva-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#090D0B" />
      <path d="M22.4 10.6A8 8 0 1 0 24 16h-7.2" fill="none" stroke="#fff" strokeWidth="2.6" strokeLinecap="round" />
      <path d="M17.6 19.2l1.9 1.9 3.7-4" fill="none" stroke="#22C55E" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function Brand({ tagline = false }) {
  return (
    <span className="brand">
      <GenvaMark />
      <span className="brand-text">
        <span className="brand-name">GENVA</span>
        {tagline && <span className="brand-tag">Intelligence. Verified.</span>}
      </span>
    </span>
  );
}
