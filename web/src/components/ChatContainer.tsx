import { useState, useRef, useEffect, useCallback } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowUp, Mic, Square, Compass, Code2, Plus, Clipboard, Folder, ArrowDown, ChevronDown } from 'lucide-react';
import { useAppStore } from '../store';
import { useSessionMessages } from '../hooks/useApi';
import { useAgentConversation } from '../hooks/useAgentConversation';
import { getModelOptions } from '../services/api';
import MessageList from './MessageList';
import RunStatus from './RunStatus';
import QuestionDialog from './QuestionDialog';
import type { AgentMode, Message, ReasoningEffort } from '../types';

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

export default function ChatContainer() {
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const messagesContainerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const contextMenuRef = useRef<HTMLDivElement>(null);
  const speechRef = useRef<SpeechRecognizer | null>(null);
  const [isListening, setIsListening] = useState(false);
  const [contextMenuOpen, setContextMenuOpen] = useState(false);
  const [showScrollButton, setShowScrollButton] = useState(false);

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
    const selected = saved === null ? info.reasoning?.default_option || '' : saved;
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
  }, [messages, agent.streamText, scrollToBottom]);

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
    const started = await agent.begin(message, currentWorkspace ? mode : 'read-only', model || undefined, effort || null);
    if (started) setInput('');
  };

  const streamingMessage: Message | null = agent.streamText ? {
    id: 'agent-stream', role: 'assistant', content: agent.streamText, timestamp: new Date().toISOString(),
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
      {isLoading && (
        <div className="border-b p-2 bg-gray-50">
          <div className="max-w-[768px] mx-auto flex items-center justify-between gap-2">
            {agent.unknown ? <span role="status" className="text-sm text-amber-800">运行状态未知</span> :
              agent.question ? <span role="status" className="text-sm">等待回答</span> : <RunStatus status="running" />}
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
            <div className="max-w-[768px] mx-auto pt-8"><MessageList messages={streamingMessage ? [...messages, streamingMessage] : messages} /><div ref={messagesEndRef} /></div>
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
        <form onSubmit={handleSubmit} className="rounded-[24px] border border-[#e8e8e8] bg-white px-3 pt-2 pb-2 shadow-[0_2px_12px_rgba(0,0,0,0.06)]">
          <textarea
            ref={inputRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            rows={2}
            placeholder="询问 CodeHarness"
            disabled={isLoading}
            aria-label="Message"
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
          <div className="relative min-w-0 shrink-0">
            <label htmlFor="agent-mode" className="sr-only">权限模式</label>
            <select id="agent-mode" value={currentWorkspace ? (isLoading && agent.runMode ? agent.runMode : mode) : 'read-only'} disabled={!currentWorkspace || isLoading} onChange={(event) => setMode(event.target.value as AgentMode)} title={(isLoading && agent.runMode ? agent.runMode : mode) === 'workspace-write' ? '可修改工作区文件，不执行命令' : '只读工作区文件'} className="max-w-[104px] appearance-none rounded-full py-2 pl-3 pr-7 text-sm text-[#555] hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555] disabled:opacity-60 sm:max-w-none">
              <option value="read-only">{currentWorkspace ? '只读' : '默认'}</option>
              <option value="workspace-write">自动</option>
            </select>
            <ChevronDown aria-hidden="true" size={14} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[#777]" />
          </div>
          <div className="relative min-w-0 shrink">
            <label htmlFor="agent-model" className="sr-only">模型</label>
            <select id="agent-model" aria-label="模型" value={isLoading && agent.runModel ? agent.runModel : model} disabled={isLoading || !modelOptions.data?.models.length} onChange={(event) => { setModel(event.target.value); }} title={modelOptions.isError ? '无法加载模型配置' : (isLoading && agent.runModel ? agent.runModel : model) || '选择模型'} className="max-w-[100px] appearance-none truncate rounded-full py-2 pl-3 pr-7 text-sm text-[#555] hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555] disabled:opacity-60 sm:max-w-[200px]">
              {!modelOptions.data?.models.length && <option value="">{modelOptions.isError ? '模型不可用' : modelOptions.isLoading ? '加载模型…' : '未配置模型'}</option>}
              {agent.runModel && !modelOptions.data?.models.some((item) => item.id === agent.runModel) && <option value={agent.runModel}>{agent.runModel}</option>}
              {modelOptions.data?.models.map((item) => <option key={item.id} value={item.id}>{item.id}</option>)}
            </select>
            <ChevronDown aria-hidden="true" size={14} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[#777]" />
          </div>
          {(modelOptions.data?.models.find((item) => item.id === (isLoading && agent.runModel ? agent.runModel : model))?.reasoning?.options.length || (isLoading && agent.runEffort)) ? <div className="relative shrink-0">
            <label htmlFor="agent-effort" className="sr-only">思考强度</label>
            <select id="agent-effort" aria-label="思考强度" aria-describedby="agent-effort-help" value={isLoading && agent.runModel ? agent.runEffort || '' : effort} disabled={isLoading || !(modelOptions.data?.models.find((item) => item.id === model)?.reasoning?.options.length)} onChange={(event) => changeEffort(event.target.value as ReasoningEffort | '')} title="思考强度由模型提供商支持情况决定" className="max-w-[110px] appearance-none truncate rounded-full py-2 pl-3 pr-7 text-sm text-[#555] hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555] disabled:opacity-60 sm:max-w-none">
              <option value="">默认思考</option>
              {isLoading && agent.runEffort && !modelOptions.data?.models.find((item) => item.id === agent.runModel)?.reasoning?.options.some((option) => option.id === agent.runEffort) && <option value={agent.runEffort}>{agent.runEffort}</option>}
              {(modelOptions.data?.models.find((item) => item.id === (isLoading && agent.runModel ? agent.runModel : model))?.reasoning?.options || []).map((option) => <option key={option.id} value={option.id}>{option.label}</option>)}
            </select>
            <span id="agent-effort-help" className="sr-only">仅显示后端配置中声明支持的思考强度。</span>
            <ChevronDown aria-hidden="true" size={14} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[#777]" />
          </div> : null}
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
