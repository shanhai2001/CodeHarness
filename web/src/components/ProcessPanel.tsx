import {
  Check,
  ChevronDown,
  Loader2,
  Sparkles,
  Wrench,
  X,
} from 'lucide-react';
import { useId, useState } from 'react';
import type { ProcessStep } from '../types';

interface ProcessPanelProps {
  steps: ProcessStep[];
  streaming?: boolean;
}

function statusLabel(step: ProcessStep) {
  if (step.status === 'running') return '运行中';
  if (step.status === 'cancelled') return '已取消';
  if (step.status === 'failed') return '失败';
  return '完成';
}

function StatusIcon({ step }: { step: ProcessStep }) {
  if (step.status === 'running') {
    return <Loader2 size={13} className="animate-spin text-[#8f8f8f]" aria-hidden="true" />;
  }
  if (step.status === 'cancelled') {
    return <X size={13} className="text-[#8f8f8f]" aria-hidden="true" />;
  }
  if (step.status === 'failed') {
    return <X size={13} className="text-red-700" aria-hidden="true" />;
  }
  return <Check size={13} className="text-[#7b8b7e]" aria-hidden="true" />;
}

export default function ProcessPanel({ steps, streaming = false }: ProcessPanelProps) {
  const [expanded, setExpanded] = useState(
    () => streaming || steps.some((step) => step.status === 'running'),
  );
  const panelId = useId();
  const modelCount = steps.filter((step) => step.kind === 'model' && step.content).length;
  const toolCount = steps.filter((step) => step.kind === 'tool').length;
  const running = streaming || steps.some((step) => step.status === 'running');
  const details = [
    modelCount ? `${modelCount} 段说明` : '',
    toolCount ? `${toolCount} 个工具` : '',
  ].filter(Boolean).join(' · ');

  return (
    <section className="mt-3 overflow-hidden rounded-xl border border-[#e8e8e8] bg-[#fafaf8]">
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={expanded}
        aria-controls={panelId}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-[#666] hover:bg-[#f4f4f2]"
      >
        {running
          ? <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          : <Sparkles size={14} aria-hidden="true" />}
        <span className="font-medium text-[#444]">
          {running ? '正在处理' : '处理过程'}
        </span>
        {details && <span className="text-[#8f8f8f]">{details}</span>}
        <ChevronDown
          size={15}
          className={`ml-auto shrink-0 transition-transform ${expanded ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {expanded && (
        <div id={panelId} className="max-h-[50vh] overflow-y-auto border-t border-[#ececea] px-3 py-2.5">
          <ol className="space-y-2.5">
            {steps.map((step) => (
              <li key={step.id} className="flex gap-2.5 text-xs leading-5">
                <span className="mt-1 flex h-4 w-4 shrink-0 items-center justify-center">
                  {step.kind === 'tool'
                    ? <Wrench size={13} className="text-[#777]" aria-hidden="true" />
                    : <Sparkles size={13} className="text-[#777]" aria-hidden="true" />}
                </span>
                <div className="min-w-0 flex-1">
                  {step.kind === 'model' ? (
                    <>
                      <div className="mb-0.5 text-[11px] font-medium text-[#999]">模型说明</div>
                      <div className="whitespace-pre-wrap break-words text-[#666]">
                        {step.content}
                      </div>
                    </>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                        <span className="font-medium text-[#555]">{step.tool || '工具'}</span>
                        <span className="inline-flex items-center gap-1 text-[#8f8f8f]">
                          <StatusIcon step={step} />
                          {statusLabel(step)}
                        </span>
                      </div>
                      {step.content && (
                        <div className="mt-0.5 whitespace-pre-wrap break-words text-[11px] text-[#8f8f8f]">
                          {step.content}
                        </div>
                      )}
                    </>
                  )}
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
