import type { ObservabilityTraceSummary } from '../../types';
import { badgeClass, dotClass, traceState } from './format';

export default function TraceStatusBadge({
  trace,
}: {
  trace: ObservabilityTraceSummary;
}) {
  const state = traceState(trace);
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-1 text-[11px] font-medium ${badgeClass(state.tone)}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${dotClass(state.tone)}`} />
      {state.label}
    </span>
  );
}
