import {
  AlertCircle,
  Check,
  ChevronDown,
  Circle,
  Clock3,
  Loader2,
  ListChecks,
  X,
} from 'lucide-react';
import { useId, useState } from 'react';
import type { PlanSnapshot, PlanTaskView } from '../types';

interface PlanPanelProps {
  plan: PlanSnapshot;
  live?: boolean;
}

function statusLabel(task: PlanTaskView) {
  if (task.status === 'in_progress') return '执行中';
  if (task.derived_status === 'ready') return '可执行';
  if (task.derived_status === 'waiting') return '等待依赖';
  if (task.derived_status === 'blocked') return '已阻塞';
  if (task.status === 'completed') return '完成';
  if (task.status === 'failed') return '失败';
  if (task.status === 'cancelled') return '已取消';
  return '待执行';
}

function StatusIcon({ task }: { task: PlanTaskView }) {
  if (task.status === 'in_progress') {
    return <Loader2 size={14} className="animate-spin text-[#7b6b4f]" aria-hidden="true" />;
  }
  if (task.status === 'completed') {
    return <Check size={14} className="text-[#5f7c63]" aria-hidden="true" />;
  }
  if (task.status === 'failed') {
    return <AlertCircle size={14} className="text-red-700" aria-hidden="true" />;
  }
  if (task.status === 'cancelled' || task.derived_status === 'blocked') {
    return <X size={14} className="text-[#8f8f8f]" aria-hidden="true" />;
  }
  if (task.derived_status === 'ready') {
    return <Circle size={14} className="text-[#5f7c63]" aria-hidden="true" />;
  }
  return <Clock3 size={14} className="text-[#8f8f8f]" aria-hidden="true" />;
}

function taskTone(task: PlanTaskView) {
  if (task.status === 'failed') return 'text-red-800';
  if (task.derived_status === 'blocked') return 'text-[#8f8f8f]';
  if (task.derived_status === 'ready') return 'text-[#2f4a35]';
  if (task.status === 'completed') return 'text-[#5f7c63]';
  return 'text-[#555]';
}

export default function PlanPanel({ plan, live = false }: PlanPanelProps) {
  const [expanded, setExpanded] = useState(true);
  const panelId = useId();
  const progress = plan.progress;

  return (
    <section className="mt-3 overflow-hidden rounded-xl border border-[#e3e2dc] bg-[#fbfaf5]">
      <button
        type="button"
        onClick={() => setExpanded((value) => !value)}
        aria-expanded={expanded}
        aria-controls={panelId}
        className="flex w-full items-center gap-2 px-3 py-2 text-left text-xs text-[#666] hover:bg-[#f5f3eb]"
      >
        <ListChecks size={14} className="text-[#7b6b4f]" aria-hidden="true" />
        <span className="font-medium text-[#444]">任务计划</span>
        <span className="text-[#8f8f8f]">
          {progress.completed}/{progress.total} 完成
          {progress.failed ? ` · ${progress.failed} 失败` : ''}
          {progress.cancelled ? ` · ${progress.cancelled} 取消` : ''}
        </span>
        {plan.ready_tasks.length > 0 && live && (
          <span className="rounded-full bg-[#edf3ec] px-2 py-0.5 text-[10px] text-[#2f4a35]">
            可执行 {plan.ready_tasks.join(', ')}
          </span>
        )}
        <span className="ml-auto text-[10px] text-[#aaa]">rev {plan.revision}</span>
        <ChevronDown
          size={15}
          className={`shrink-0 transition-transform ${expanded ? 'rotate-180' : ''}`}
          aria-hidden="true"
        />
      </button>

      {expanded && (
        <div id={panelId} className="max-h-[42vh] overflow-y-auto border-t border-[#ece9dd] px-3 py-2">
          {plan.explanation && (
            <p className="mb-2 whitespace-pre-wrap break-words text-[11px] leading-5 text-[#8a806c]">
              {plan.explanation}
            </p>
          )}
          <ol className="space-y-1.5">
            {plan.tasks.map((task) => (
              <li key={task.id} className="flex gap-2 text-xs leading-5">
                <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
                  <StatusIcon task={task} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className="font-mono text-[11px] text-[#8a806c]">{task.id}</span>
                    <span className={`font-medium ${taskTone(task)}`}>{task.description}</span>
                    <span className="text-[10px] text-[#999]">{statusLabel(task)}</span>
                  </div>
                  {task.depends_on.length > 0 && (
                    <div className="text-[10px] text-[#aaa]">
                      依赖：{task.depends_on.join(', ')}
                    </div>
                  )}
                  {task.waiting_on.length > 0 && (
                    <div className="text-[10px] text-[#8a806c]">
                      等待：{task.waiting_on.join(', ')}
                    </div>
                  )}
                  {task.blocked_by.length > 0 && (
                    <div className="text-[10px] text-red-700/80">
                      阻塞原因：{task.blocked_by.join(', ')}
                    </div>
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
