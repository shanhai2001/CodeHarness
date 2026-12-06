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
    {open && <div role="menu" aria-label={label} className={panelClass}>
      <p className="px-3 pb-1 pt-2 text-[11px] font-medium text-[#999]">{label}</p>
      {options.map((option) => <button key={option.id} type="button" role="menuitemradio" aria-checked={option.id === value} onClick={() => { onChange(option.id); setOpen(false); }} className="flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-[#f5f5f4] focus-visible:bg-[#f5f5f4] focus-visible:outline-none">
        <span className="min-w-0"><span className="block truncate text-sm text-[#252525]">{option.label}</span>{option.description && <span className="mt-0.5 block text-xs text-[#888]">{option.description}</span>}</span>
        {option.id === value && <Check size={16} className="shrink-0 text-[#292929]" aria-hidden="true" />}
      </button>)}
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
  const sliderOptions = isToggle ? [...options].sort((a, b) => (a.id === 'off' ? -1 : b.id === 'off' ? 1 : 0)) : options;
  const title = isToggle ? '思考模式' : '思考强度';
  const index = Math.max(0, sliderOptions.findIndex((option) => option.id === value) + 1);
  const currentLabel = sliderOptions.find((option) => option.id === value)?.label || '默认';
  return <div ref={ref} className="relative shrink-0" onKeyDown={(event) => {
    if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); ref.current?.querySelector('button')?.focus(); }
  }}>
    <button type="button" aria-label={`${title}：${currentLabel}`} aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)} className={triggerClass}>
      <SlidersHorizontal size={14} aria-hidden="true" /><span>{currentLabel}</span><ChevronDown size={14} aria-hidden="true" />
    </button>
    {open && <div className={`${panelClass} left-auto right-0 w-72 p-4`}>
      <div className="flex items-start justify-between gap-3"><div><p className="text-sm font-semibold text-[#252525]">{title}</p><p className="mt-1 text-xs leading-5 text-[#888]">{isToggle ? '选择是否启用模型思考' : '按任务需要调整模型的思考程度'}</p></div><span className="rounded-full bg-[#f1f1ef] px-2.5 py-1 text-xs font-medium text-[#555]">{currentLabel}</span></div>
      {isToggle ? <div className="mt-4 grid grid-cols-3 gap-1 rounded-xl bg-[#f4f4f2] p-1" role="group" aria-label="思考模式">
        {[{ id: '', label: '默认' }, ...sliderOptions].map((option) => <button key={option.id} type="button" aria-pressed={value === option.id} onClick={() => onChange(option.id as ReasoningEffort | '')} className={`rounded-lg px-2 py-2 text-xs font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] ${value === option.id ? 'bg-white text-[#222] shadow-sm' : 'text-[#777] hover:text-[#222]'}`}>{option.label}</button>)}
      </div> : <>
        <input type="range" aria-label={title} aria-valuetext={currentLabel} min={0} max={sliderOptions.length} step={1} value={index} onChange={(event) => onChange(Number(event.target.value) === 0 ? '' : sliderOptions[Number(event.target.value) - 1].id)} className="mt-5 h-5 w-full cursor-pointer accent-[#242424] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]" />
        <div className="mt-1 flex justify-between gap-2 text-[11px] text-[#888]"><span>默认</span>{sliderOptions.map((option) => <span key={option.id}>{option.label}</span>)}</div>
      </>}
      <p className="mt-3 border-t border-[#f0f0ee] pt-3 text-xs leading-5 text-[#999]">选择默认时使用供应商的设置。</p>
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
    <ChoiceMenu label={modelError ? '无法加载模型配置' : '模型'} value={model} options={models.map((item) => ({ id: item.id, label: item.display_name }))} disabled={disabled || !models.length} onChange={onModelChange} />
    {info?.reasoning?.options.length ? <ReasoningSlider options={info.reasoning.options} value={effort} disabled={disabled} onChange={onEffortChange} /> : null}
  </>;
}
