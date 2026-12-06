import { Check, ChevronDown, SlidersHorizontal } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { AgentMode, ModelOptions, ReasoningEffort } from '../types';

type Option = { id: string; label: string; description?: string };

const triggerClass = 'inline-flex h-9 max-w-[150px] items-center gap-1 rounded-full px-3 text-[13px] font-medium text-[#666] transition-colors hover:bg-[#f0f0ef] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50 sm:max-w-[220px]';
const panelClass = 'absolute bottom-full left-0 z-20 mb-2 w-64 max-w-[calc(100vw-2rem)] rounded-2xl border border-[#ececea] bg-white p-1.5 shadow-[0_12px_36px_rgba(0,0,0,0.14)]';

function ChoiceMenu({ label, value, options, disabled, onChange }: { label: string; value: string; options: Option[]; disabled?: boolean; onChange: (value: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open]);
  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);
  const selected = options.find((option) => option.id === value);
  return <div ref={ref} className="relative min-w-0 shrink" onKeyDown={(event) => {
    if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); ref.current?.querySelector('button')?.focus(); }
    if (open && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) {
      const items = Array.from(ref.current?.querySelectorAll<HTMLButtonElement>('[role="menuitemradio"]') || []);
      if (!items.length) return;
      event.preventDefault();
      const index = items.indexOf(document.activeElement as HTMLButtonElement);
      items[(index + (event.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length].focus();
    }
  }}>
    <button type="button" aria-label={label} aria-haspopup="menu" aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)} className={triggerClass}>
      <span className="truncate">{selected?.label || value || label}</span><ChevronDown size={14} className={`shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
    </button>
    {open && <div role="menu" aria-label={label} className={`${panelClass} flex max-h-[min(60vh,25rem)] flex-col overflow-hidden p-0`}>
      <p className="shrink-0 px-4 pb-1 pt-3 text-[11px] font-medium text-[#999]">{label}</p>
      <div className="min-h-0 overflow-y-auto overscroll-contain p-1.5">
        {options.map((option) => <button key={option.id} type="button" role="menuitemradio" aria-checked={option.id === value} onClick={() => { onChange(option.id); setOpen(false); }} className="flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-[#f5f5f4] focus-visible:bg-[#f5f5f4] focus-visible:outline-none">
          <span className="min-w-0"><span className="block truncate text-sm text-[#252525]">{option.label}</span>{option.description && <span className="mt-0.5 block text-xs text-[#888]">{option.description}</span>}</span>
          {option.id === value && <Check size={16} className="shrink-0 text-[#292929]" aria-hidden="true" />}
        </button>)}
      </div>
    </div>}
  </div>;
}

function ReasoningSlider({ options, value, disabled, onChange }: { options: { id: ReasoningEffort; label: string }[]; value: ReasoningEffort | ''; disabled: boolean; onChange: (value: ReasoningEffort | '') => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open]);
  useEffect(() => { if (disabled) setOpen(false); }, [disabled]);
  const isToggle = options.every((option) => option.id === 'on' || option.id === 'off');
  const effortLabels: Partial<Record<ReasoningEffort, string>> = { none: '无', off: '无', low: '轻度', medium: '中度', high: '高度', xhigh: '更高', max: '最高' };
  const sliderOptions = isToggle ? [...options].sort((a, b) => (a.id === 'off' ? -1 : b.id === 'off' ? 1 : 0)) : options.map((option) => ({ ...option, label: effortLabels[option.id] || option.label }));
  const title = isToggle ? '思考模式' : '思考强度';
  const index = Math.max(0, sliderOptions.findIndex((option) => option.id === value));
  const progress = value && sliderOptions.length > 1 ? (index / (sliderOptions.length - 1)) * 100 : 0;
  const currentLabel = sliderOptions.find((option) => option.id === value)?.label || '默认';
  return <div ref={ref} className="relative shrink-0" onKeyDown={(event) => {
    if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); ref.current?.querySelector('button')?.focus(); }
  }}>
    <button type="button" aria-label={`${title}：${currentLabel}`} aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)} className={triggerClass}>
      <SlidersHorizontal size={14} aria-hidden="true" /><span>{currentLabel}</span><ChevronDown size={14} aria-hidden="true" />
    </button>
    {open && <div className={`${panelClass} left-auto right-0 w-64 p-3`}>
      {isToggle ? <>
        <p className="pb-1 text-center text-sm font-medium text-[#222]">思考模式</p>
        <div className="mt-2 grid grid-cols-3 gap-1 rounded-xl bg-[#f4f4f2] p-1" role="group" aria-label="思考模式">
          {[{ id: '', label: '默认' }, ...sliderOptions].map((option) => <button key={option.id} type="button" aria-pressed={value === option.id} onClick={() => onChange(option.id as ReasoningEffort | '')} className={`rounded-lg px-2 py-2 text-xs font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] ${value === option.id ? 'bg-white text-[#222] shadow-sm' : 'text-[#777] hover:text-[#222]'}`}>{option.label}</button>)}
        </div>
      </> : <>
        <div className="relative flex items-center justify-center pb-3 text-sm font-medium text-[#1f1f1f]">
          <span>{currentLabel}</span>
          <button type="button" onClick={() => onChange('')} aria-label="使用供应商默认思考强度" className="absolute right-0 rounded-md px-1.5 py-1 text-xs text-[#777] hover:bg-[#f3f3f3] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">重置</button>
        </div>
        <input type="range" aria-label={title} aria-valuetext={currentLabel} min={0} max={Math.max(0, sliderOptions.length - 1)} step={1} value={index} onPointerDown={() => { if (!value) onChange(sliderOptions[0].id); }} onKeyDown={(event) => { if (!value && (event.key === 'ArrowLeft' || event.key === 'ArrowDown' || event.key === 'Home')) { event.preventDefault(); onChange(sliderOptions[0].id); } }} onChange={(event) => onChange(sliderOptions[Number(event.target.value)].id)} style={{ background: `linear-gradient(to right, #1683f8 ${progress}%, #e5e5e5 ${progress}%)` }} className="thinking-range block w-full cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#777]" />
        <div className="mt-2 flex justify-between gap-1 text-[11px] text-[#888]" aria-hidden="true">{sliderOptions.map((option) => <span key={option.id}>{option.label}</span>)}</div>
      </>}
    </div>}
  </div>;
}

export default function ComposerSettings({ mode, onModeChange, model, onModelChange, models, effort, onEffortChange, disabled, hasWorkspace, modelError }: {
  mode: AgentMode; onModeChange: (mode: AgentMode) => void; model: string; onModelChange: (model: string) => void;
  models: ModelOptions['models']; effort: ReasoningEffort | ''; onEffortChange: (effort: ReasoningEffort | '') => void;
  disabled: boolean; hasWorkspace: boolean; modelError: boolean;
}) {
  const info = models.find((item) => item.id === model);
  const modeOptions: Option[] = hasWorkspace ? [
    { id: 'read-only', label: '只读', description: '查看工作空间，不修改文件' },
    { id: 'workspace-write', label: '自动', description: '允许修改工作空间文件' },
  ] : [{ id: 'read-only', label: '默认', description: '选择工作空间后可更改模式' }];
  return <>
    <ChoiceMenu label="工作模式" value={mode} options={modeOptions} disabled={disabled || !hasWorkspace} onChange={(value) => onModeChange(value as AgentMode)} />
    <ChoiceMenu label={modelError ? '无法加载模型配置' : '模型'} value={model} options={models.map((item) => ({ id: item.id, label: item.display_name, description: [item.provider_name, item.reasoning_supported ? '支持思考' : undefined].filter(Boolean).join(' · ') || undefined }))} disabled={disabled || !models.length} onChange={onModelChange} />
    {info?.reasoning?.options.length ? <ReasoningSlider options={info.reasoning.options} value={effort} disabled={disabled} onChange={onEffortChange} /> : null}
  </>;
}
