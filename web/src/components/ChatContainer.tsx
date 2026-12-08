import { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowUp, Mic, Square, Compass, Code2, Plus, Clipboard, Folder, ArrowDown, Puzzle, X } from 'lucide-react';
import { useAppStore } from '../store';
import { useSessionMessages } from '../hooks/useApi';
import { useAgentConversation } from '../hooks/useAgentConversation';
import { getModelOptions, getSkills } from '../services/api';
import MessageList from './MessageList';
import QuestionDialog from './QuestionDialog';
import ComposerSettings from './ComposerSettings';
import type { AgentMode, Message, ReasoningEffort, SkillSummary } from '../types';

interface SpeechResultEvent extends Event {
  results: ArrayLike<{ isFinal: boolean; [index: number]: { transcript: string } }>;
  resultIndex: number;
}

interface SpeechRecognizer {
  lang: string;
  interimResults: boolean;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

const SpeechRecognition = (window as typeof window & {
  SpeechRecognition?: new () => SpeechRecognizer;
  webkitSpeechRecognition?: new () => SpeechRecognizer;
}).SpeechRecognition || (window as typeof window & {
  webkitSpeechRecognition?: new () => SpeechRecognizer;
}).webkitSpeechRecognition;

export default function ChatContainer({ onOpenMcp }: { onOpenMcp?: () => void }) {
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const contextMenuRef = useRef<HTMLDivElement>(null);
  const speechRef = useRef<SpeechRecognizer | null>(null);
  const [isListening, setIsListening] = useState(false);
  const [contextMenuOpen, setContextMenuOpen] = useState(false);
  const [showScrollButton, setShowScrollButton] = useState(false);
  const [selectedSkills, setSelectedSkills] = useState<SkillSummary[]>([]);
  const [slashMenuOpen, setSlashMenuOpen] = useState(false);
  const [slashIndex, setSlashIndex] = useState(0);

  // Use ref to track user scroll intent, avoiding race conditions from state updates
  const userScrolledAwayRef = useRef(false);
  const shouldAutoScrollRef = useRef(true);

  const [mode, setMode] = useState<AgentMode>('read-only');
  const [model, setModel] = useState('');
  const [effort, setEffort] = useState<ReasoningEffort | ''>('');
  const modelOptions = useQuery({ queryKey: ['model-options'], queryFn: getModelOptions, staleTime: 60000 });

  useEffect(() => {
    const data = modelOptions.data;
    if (!data) return;
    setModel((current) => data.models.some((item) => item.id === current) ? current : data.default_model || '');
  }, [modelOptions.data]);

  useEffect(() => {
    const info = modelOptions.data?.models.find((item) => item.id === model);
    if (!info) return;
    const allowed = info.reasoning?.options.map((option) => option.id) || [];
    let saved: string | null = null;
    try { saved = localStorage.getItem(`codeharness:reasoning:${info.provider_id}:${info.id}`); } catch { /* storage may be unavailable */ }
    const selected = saved === null ? '' : saved;
    setEffort(selected && allowed.includes(selected as ReasoningEffort) ? selected as ReasoningEffort : '');
  }, [model, modelOptions.data]);

  const changeEffort = (value: ReasoningEffort | '') => {
    setEffort(value);
    const info = modelOptions.data?.models.find((item) => item.id === model);
    if (info) {
      try { localStorage.setItem(`codeharness:reasoning:${info.provider_id}:${info.id}`, value); } catch { /* storage may be unavailable */ }
    }
  };

  const {
    currentWorkspace,
    currentSession,
    drafts,
    setDraft,
    messages,
    setMessages,
    isLoading,
    setError,
  } = useAppStore();
  const skillOptions = useQuery({
    queryKey: ['skill-options', currentWorkspace?.id || '-'],
    queryFn: () => getSkills(currentWorkspace?.id, { availableOnly: true }),
    staleTime: 30000,
  });

  const draftKey = `${currentWorkspace?.id || '-'}:${currentSession?.id || ''}`;
  const input = drafts[draftKey] || '';
  const setInput = (value: string | ((previous: string) => string)) => setDraft(draftKey, value);

  const agent = useAgentConversation(currentWorkspace?.id || '-', currentSession?.id || null);
  const history = useSessionMessages(currentWorkspace?.id || '-', currentSession?.id || '');
  const emptyConversation = messages.length === 0 && !currentSession && !isLoading;

  useEffect(() => {
    if (currentSession && history.data) setMessages(history.data);
  }, [currentSession, history.data, setMessages]);

  const scrollToBottom = useCallback((smooth = true) => {
    const element = messagesEndRef.current;
    if (!element) return;
    element.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto' });
  }, []);

  // User scroll listener - only updates refs and button visibility
  useEffect(() => {
    const container = messagesContainerRef.current;
    if (!container) return;

    let timeoutId: number | undefined;
    const handleScroll = () => {
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
      timeoutId = window.setTimeout(() => {
        const { scrollTop, scrollHeight, clientHeight } = container;
        const distanceFromBottom = scrollHeight - scrollTop - clientHeight;
        const nearBottom = distanceFromBottom < 150;

        // Track user intent via ref to avoid state-triggered re-renders
        userScrolledAwayRef.current = !nearBottom;
        shouldAutoScrollRef.current = nearBottom;
        setShowScrollButton(!nearBottom && messages.length > 0);
      }, 100);
    };

    container.addEventListener('scroll', handleScroll, { passive: true });

    return () => {
      container.removeEventListener('scroll', handleScroll);
      if (timeoutId !== undefined) window.clearTimeout(timeoutId);
    };
  }, [messages.length]);

  // Auto-scroll on new messages only if user hasn't scrolled away
  useEffect(() => {
    if (messages.length === 0) return;

    // Check scroll intent before content grows to avoid misjudging position
    if (shouldAutoScrollRef.current) {
      scrollToBottom(false);
    }
  }, [messages, agent.streamText, agent.processSteps, agent.plan, scrollToBottom]);

  useEffect(() => {
    const textarea = inputRef.current;
    if (textarea) {
      textarea.style.height = 'auto';
      textarea.style.height = `${Math.min(textarea.scrollHeight, 192)}px`;
    }
  }, [input]);

  useEffect(() => {
    if (!contextMenuOpen) return;
    const dismiss = (event: PointerEvent) => {
      if (!contextMenuRef.current?.contains(event.target as Node)) setContextMenuOpen(false);
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [contextMenuOpen]);

  useEffect(() => {
    // Reset UI state when switching sessions/workspaces
    setIsListening(false);
    setContextMenuOpen(false);
    setShowScrollButton(false);
    setSelectedSkills([]);
    setSlashMenuOpen(false);
    setSlashIndex(0);

    // Reset scroll state when switching sessions
    userScrolledAwayRef.current = false;
    shouldAutoScrollRef.current = true;
    scrollToBottom(false);

    return () => {
      const recognition = speechRef.current;
      speechRef.current = null;
      recognition?.abort();
    };
  }, [currentWorkspace?.id, currentSession?.id, scrollToBottom]);

  const toggleDictation = () => {
    if (speechRef.current) {
      speechRef.current.stop();
      return;
    }
    if (!SpeechRecognition) return;
    const recognition = new SpeechRecognition();
    recognition.lang = 'zh-CN';
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      if (speechRef.current !== recognition) return;
      const transcript = Array.from(event.results).slice(event.resultIndex)
        .filter((result) => result.isFinal).map((result) => result[0].transcript).join('');
      if (transcript) setInput((previous) => previous + transcript);
    };
    recognition.onerror = () => {
      if (speechRef.current === recognition) setError('语音识别失败，请检查麦克风权限或网络连接。');
    };
    recognition.onend = () => {
      if (speechRef.current === recognition) {
        speechRef.current = null;
        setIsListening(false);
      }
    };
    speechRef.current = recognition;
    try {
      recognition.start();
      setIsListening(true);
    } catch {
      speechRef.current = null;
      setError('无法启动语音识别。');
    }
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const message = input.trim();
    if (!message || isLoading) return;
    if (message === '/mcp') {
      onOpenMcp?.();
      setInput('');
      setSlashMenuOpen(false);
      return;
    }
    const started = await agent.begin(
      message,
      currentWorkspace ? mode : 'read-only',
      model || undefined,
      effort || null,
      selectedSkills.map((skill) => skill.id),
    );
    if (started) {
      setInput('');
      setSelectedSkills([]);
      setSlashMenuOpen(false);
    }
  };

  const slashCommand = /^\/[a-z0-9-]*$/i.test(input);
  const slashQuery = slashCommand ? input.slice(1) : '';
  const slashMatches = useMemo(() => {
    const skills = skillOptions.data?.items || [];
    const needle = slashQuery.toLocaleLowerCase();
    return skills
      .filter((skill) => !needle || `${skill.name} ${skill.description}`.toLocaleLowerCase().includes(needle))
      .slice(0, 8);
  }, [skillOptions.data?.items, slashQuery]);
  const slashVisible = slashMenuOpen && slashCommand;

  const chooseSkill = (skill: SkillSummary) => {
    setSelectedSkills((current) => (
      current.some((item) => item.id === skill.id) ? current : [...current, skill]
    ));
    setInput('');
    setSlashMenuOpen(false);
    setSlashIndex(0);
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const liveMessage: Message | null = agent.streamText || agent.processSteps.length > 0 || agent.plan ? {
    id: 'agent-stream',
    role: 'assistant',
    content: agent.streamText,
    timestamp: new Date().toISOString(),
    process_steps: agent.processSteps,
    plan: agent.plan,
    streaming: true,
  } : null;

  return (
    <div className="flex flex-col h-full">
      {agent.question && (
        <QuestionDialog
          key={agent.question.tool_call_id}
          question={agent.question.question}
          kind={agent.question.kind}
          options={agent.question.options.map((option) => ({ value: option, label: option }))}
          onSubmit={agent.answer}
          onCancel={agent.cancel}
          error={agent.answerError}
          submitting={agent.answerPending}
        />
      )}
      {isLoading && (agent.unknown || agent.question) && (
        <div className="border-b p-2 bg-gray-50">
          <div className="max-w-[768px] mx-auto flex items-center justify-between gap-2">
            {agent.unknown
              ? <span role="status" className="text-sm text-amber-800">请求状态未知，请检查运行状态，避免重复发送。</span>
              : <span role="status" className="text-sm">等待回答</span>}
            <div className="flex items-center gap-2">
              {agent.unknown && <button type="button" onClick={agent.check} className="text-sm underline">检查状态</button>}
              {agent.unknown && agent.tracked && <button type="button" onClick={agent.recover} className="text-sm underline">尝试安全恢复</button>}
            </div>
          </div>
        </div>
      )}

      {/* Top spacer for empty conversation centering */}
      {emptyConversation && <div className="flex-1" />}

      {/* Messages area */}
      <div ref={messagesContainerRef} className={`${emptyConversation ? (currentWorkspace ? 'relative -top-[16px]' : 'relative -top-[52px]') : 'flex-1 overflow-y-auto'} px-4 relative`}>
        {emptyConversation ? (
          <div className="text-center">
            <h2 className="text-2xl font-medium leading-7 mt-2">今天想聊点什么？</h2>
          </div>
        ) : history.isError && currentSession ? (
          <div role="alert" className="max-w-[768px] mx-auto pt-8 text-sm text-red-700">无法加载此会话。</div>
        ) : history.isLoading && currentSession ? (
          <div className="max-w-[768px] mx-auto pt-8 text-sm text-gray-500">正在加载会话…</div>
        ) : (
          <>
            <div className="max-w-[768px] mx-auto pt-8"><MessageList messages={liveMessage ? [...messages, liveMessage] : messages} /><div ref={messagesEndRef} /></div>
            {showScrollButton && (
              <div className="sticky bottom-4 left-0 right-0 flex justify-center pointer-events-none">
                <button
                  type="button"
                  onClick={() => {
                    userScrolledAwayRef.current = false;
                    shouldAutoScrollRef.current = true;
                    scrollToBottom();
                  }}
                  aria-label="滚动到底部"
                  className="pointer-events-auto w-10 h-10 rounded-full bg-white border border-[#e8e8e8] shadow-lg flex items-center justify-center hover:bg-[#f1f1f1] transition-colors text-[#171717]"
                >
                  <ArrowDown size={20} />
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {/* Input area */}
      <div className={`px-4 pb-5 pt-2 shrink-0${emptyConversation ? (currentWorkspace ? ' relative top-[12px]' : ' relative -top-[52px]') : ''}`}>
        <div className="max-w-[768px] mx-auto">
        {!emptyConversation && <p className="text-center text-xs text-[#999] mb-2">CodeHarness 可能会出错。请核查重要信息。</p>}
        <form onSubmit={handleSubmit} className="relative rounded-[24px] border border-[#e8e8e8] bg-white px-3 pt-2 pb-2 shadow-[0_2px_12px_rgba(0,0,0,0.06)]">
          {slashVisible && (
            <div
              id="skill-command-menu"
              role="listbox"
              aria-label="Skills"
              className="absolute bottom-full left-0 right-0 z-20 mb-2 max-h-[320px] overflow-y-auto rounded-2xl border border-[#e5e5e1] bg-white p-1.5 shadow-[0_12px_40px_rgba(0,0,0,0.16)]"
            >
              <div className="px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#999]">Skills</div>
              {skillOptions.isLoading ? (
                <div className="px-3 py-3 text-sm text-[#888]">正在加载 Skills…</div>
              ) : slashMatches.length ? slashMatches.map((skill, index) => (
                <button
                  key={skill.id}
                  type="button"
                  role="option"
                  aria-selected={slashIndex === index}
                  onMouseEnter={() => setSlashIndex(index)}
                  onClick={() => chooseSkill(skill)}
                  className={`flex w-full items-start gap-3 rounded-xl px-3 py-2 text-left ${slashIndex === index ? 'bg-[#f1f1ee]' : 'hover:bg-[#f7f7f5]'}`}
                >
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#ecece8] text-[#555]"><Puzzle size={14} /></span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium">{skill.name}</span>
                    <span className="mt-0.5 block truncate text-xs text-[#777]">{skill.description}</span>
                  </span>
                  <span className="shrink-0 rounded-full bg-white px-2 py-0.5 text-[10px] text-[#777] ring-1 ring-[#e4e4e0]">{skill.policy === 'auto' ? '自动可用' : '手动'}</span>
                </button>
              )) : (
                <div className="px-3 py-3 text-sm text-[#888]">
                  {skillOptions.data?.items.length ? '没有匹配的 Skill' : '没有已信任且可用的 Skill。可先在设置中导入并确认信任。'}
                </div>
              )}
              <div className="mt-1 border-t border-[#eeeeeb] px-3 py-2 text-[11px] text-[#999]">↑↓ 选择 · Enter 添加 · Esc 关闭</div>
            </div>
          )}
          {selectedSkills.length > 0 && (
            <div className="flex flex-wrap gap-1.5 px-1 pt-1">
              {selectedSkills.map((skill) => (
                <span key={skill.id} className="inline-flex max-w-full items-center gap-1 rounded-full bg-[#eef0f4] px-2.5 py-1 text-xs font-medium text-[#3e526a]">
                  <Puzzle size={12} aria-hidden="true" />
                  <span className="truncate">{skill.name}</span>
                  <button type="button" aria-label={`移除 ${skill.name}`} onClick={() => setSelectedSkills((current) => current.filter((item) => item.id !== skill.id))} className="rounded-full p-0.5 hover:bg-black/10"><X size={12} /></button>
                </span>
              ))}
            </div>
          )}
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => {
              const value = e.target.value;
              setInput(value);
              const commandMode = /^\/[a-z0-9-]*$/i.test(value);
              setSlashMenuOpen(commandMode);
              if (commandMode) setSlashIndex(0);
            }}
            onKeyDown={(event) => {
              if (slashVisible && (event.key === 'ArrowDown' || event.key === 'ArrowUp') && slashMatches.length) {
                event.preventDefault();
                const next = event.key === 'ArrowDown'
                  ? (slashIndex + 1) % slashMatches.length
                  : (slashIndex <= 0 ? slashMatches.length - 1 : slashIndex - 1);
                setSlashIndex(next);
                return;
              }
              if (slashVisible && event.key === 'Escape') {
                event.preventDefault();
                setSlashMenuOpen(false);
                return;
              }
              if (slashVisible && event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && slashMatches.length) {
                event.preventDefault();
                chooseSkill(slashMatches[Math.min(slashIndex, slashMatches.length - 1)]);
                return;
              }
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            rows={2}
            placeholder="询问 CodeHarness"
            disabled={isLoading}
            aria-label="Message"
            aria-controls={slashVisible ? 'skill-command-menu' : undefined}
            aria-expanded={slashVisible}
            className="block w-full min-w-0 px-2 py-3 bg-transparent outline-none text-[15px] leading-6 placeholder:text-[#999] disabled:cursor-not-allowed resize-none max-h-48"
          />
          <div className="flex min-w-0 flex-wrap items-center gap-1">
          <div ref={contextMenuRef} className="relative shrink-0" onKeyDown={(event) => {
            if (event.key === 'Escape') { setContextMenuOpen(false); event.currentTarget.querySelector('button')?.focus(); }
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
              const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role=menuitem]'));
              if (!items.length) return;
              event.preventDefault();
              const index = items.indexOf(document.activeElement as HTMLButtonElement);
              const next = event.key === 'ArrowDown' ? (index + 1) % items.length : (index <= 0 ? items.length - 1 : index - 1);
              items[next].focus();
            }
          }}>
            <button type="button" aria-label="添加上下文" aria-expanded={contextMenuOpen} disabled={isLoading} onClick={() => setContextMenuOpen((open) => !open)} className="p-2 rounded-full hover:bg-[#f1f1f1] disabled:opacity-40"><Plus size={20} /></button>
            {contextMenuOpen && <div role="menu" className="absolute bottom-full left-0 mb-2 w-56 rounded-xl border border-[#e8e8e8] bg-white p-1.5 shadow-lg z-10">
              <button type="button" role="menuitem" onClick={async () => {
                try {
                  const text = await navigator.clipboard.readText();
                  setInput((previous) => previous + text);
                  inputRef.current?.focus();
                } catch { setError('无法读取剪贴板，请检查浏览器权限。'); }
                setContextMenuOpen(false);
              }} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"><Clipboard size={16} />粘贴剪贴板文本</button>
              <button type="button" role="menuitem" disabled={!currentWorkspace} onClick={() => {
                if (currentWorkspace) setInput((previous) => previous + currentWorkspace.root_path);
                setContextMenuOpen(false);
                inputRef.current?.focus();
              }} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"><Folder size={16} />插入工作空间路径</button>
            </div>}
          </div>
          <ComposerSettings
            mode={currentWorkspace ? (isLoading && agent.runMode ? agent.runMode : mode) : 'read-only'}
            onModeChange={setMode}
            model={isLoading && agent.runModel ? agent.runModel : model}
            onModelChange={setModel}
            models={modelOptions.data?.models || []}
            effort={isLoading && agent.runModel ? agent.runEffort || '' : effort}
            onEffortChange={changeEffort}
            disabled={isLoading}
            hasWorkspace={!!currentWorkspace}
            modelError={modelOptions.isError}
          />
          <div className="flex-1" />
          {SpeechRecognition && <button type="button" onClick={toggleDictation} disabled={isLoading} aria-label={isListening ? '停止语音输入' : '语音输入'} title={isListening ? '停止语音输入' : '语音输入（使用浏览器语音识别）'} className="p-2 rounded-full hover:bg-[#f1f1f1] disabled:opacity-40">
            {isListening ? <Square size={20} /> : <Mic size={20} />}
          </button>}
          {isLoading ? (
            <button
              type="button"
              onClick={agent.cancel}
              disabled={!agent.tracked}
              aria-label="停止生成"
              title={agent.tracked ? '停止生成' : '等待运行启动'}
              className="w-9 h-9 shrink-0 rounded-full bg-[#171717] text-white flex items-center justify-center disabled:bg-[#d7d7d7] disabled:cursor-not-allowed"
            >
              <Square size={14} fill="currentColor" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!input.trim()}
              aria-label="发送消息"
              className="w-9 h-9 shrink-0 rounded-full bg-[#171717] text-white flex items-center justify-center disabled:bg-[#d7d7d7] disabled:cursor-not-allowed"
            >
              <ArrowUp size={20} aria-hidden="true" />
            </button>
          )}
          </div>
        </form>
        {emptyConversation && currentWorkspace && <div className="mt-6 space-y-1 text-[#8f8f8f]">
          <button type="button" onClick={() => { setInput('帮我了解这个项目的结构和主要功能'); inputRef.current?.focus(); }} className="flex w-full items-center gap-3 rounded-lg px-4 py-2 text-left text-sm hover:bg-[#f0f0f0] hover:text-[#333]">
            <Compass size={19} /> 帮我了解这个项目的结构和主要功能
          </button>
          <button type="button" onClick={() => { setInput('帮我检查这个项目中可能存在的问题'); inputRef.current?.focus(); }} className="flex w-full items-center gap-3 rounded-lg px-4 py-2 text-left text-sm hover:bg-[#f0f0f0] hover:text-[#333]">
            <Code2 size={19} /> 帮我检查这个项目中可能存在的问题
          </button>
        </div>}
        </div>
      </div>

      {/* Bottom spacer for empty conversation centering */}
      {emptyConversation && <div className="flex-1" />}
    </div>
  );
}
