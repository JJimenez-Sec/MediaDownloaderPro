interface Props {
  /** 0..100 o null = indeterminado */
  percent: number | null;
  active?: boolean;
  height?: string;
}

export default function ProgressBar({ percent, active = true, height = "h-2.5" }: Props) {
  const indeterminate = percent == null;
  return (
    <div className={`relative ${height} w-full overflow-hidden rounded-full bg-white/[0.07]`}>
      {indeterminate ? (
        <div className="grad-bg indeterminate absolute inset-y-0 rounded-full" />
      ) : (
        <div
          className="grad-bg absolute inset-y-0 left-0 overflow-hidden rounded-full transition-[width] duration-300 ease-out"
          style={{ width: `${Math.max(percent, 1.5)}%` }}
        >
          {active && percent < 100 && <div className="shimmer absolute inset-0" />}
        </div>
      )}
    </div>
  );
}
