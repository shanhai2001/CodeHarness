import { useState, useRef, useEffect, useCallback } from 'react';
import { ArrowUp, Mic, Square, Compass, Code2, Plus, Clipboard, Folder, ArrowDown, StopCircle } from 'lucide-react';
import { useAppStore } from '../store';
import { useCreateRun, useSessionMessages, useCancelRun } from '../hooks/useApi';
import { ApiError } from '../services/api';
import MessageList from './MessageList';
import RunStatus from './RunStatus';
import RequestRecovery from './RequestRecovery';
import type { Message } from '../types';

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

  // Synchronous lock to prevent duplicate submissions
  const submittingRef = useRef(false);

  // Track which session/workspace a pending request belongs to
  const pendingRequestContextRef = useRef<{ workspaceId: string; sessionId: string | null } | null>(null);

  // Track current running request for cancellation
  const currentRunIdRef = useRef<string | null>(null);

  const {
    currentWorkspace,
    currentSession,
    setCurrentSession,
    drafts,
    setDraft,
    messages,
    addMessage,
    setMessages,
    isLoading,
    setIsLoading,
    setError,
    pendingRun,
    setPendingRun,
  } = useAppStore();

  const draftKey = `${currentWorkspace?.id || ''}:${currentSession?.id || ''}`;
  const input = drafts[draftKey] || '';
  const setInput = (value: string | ((previous: string) => string)) => setDraft(draftKey, value);

  const createRun = useCreateRun(currentWorkspace?.id || '');
  const cancelRun = useCancelRun(currentWorkspace?.id || '');
  const history = useSessionMessages(currentWorkspace?.id || '', currentSession?.id || '');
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
  }, [messages, scrollToBottom]);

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
    // Do NOT reset isLoading/submittingRef/error - switching doesn't prove server task ended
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!input.trim() || !currentWorkspace) return;

    // Prevent duplicate submissions using synchronous ref check
    // Also check store's isLoading in case of race conditions
    if (submittingRef.current || isLoading) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: input.trim(),
      timestamp: new Date().toISOString(),
    };

    // Lock immediately before any async operations
    submittingRef.current = true;
    setIsLoading(true);
    setError(null);

    // Track request context to prevent cross-session pollution
    pendingRequestContextRef.current = {
      workspaceId: currentWorkspace.id,
      sessionId: currentSession?.id || null,
    };

    try {
      const run = await createRun.mutateAsync({
        user_message: userMessage.content,
        session_id: currentSession?.id,
      });

      // Track current run for cancellation
      currentRunIdRef.current = run.run_id;

      // Store run info for recovery if needed
      setPendingRun({
        runId: run.run_id,
        workspaceId: currentWorkspace.id,
        sessionId: run.session_id,
        userMessage: userMessage.content,
        timestamp: Date.now(),
      });

      // Check if user switched sessions/workspaces during the request
      // Use getState() to get current store state, not closure state
      const currentState = useAppStore.getState();
      const stillInSameContext =
        pendingRequestContextRef.current?.workspaceId === currentState.currentWorkspace?.id &&
        pendingRequestContextRef.current?.sessionId === (currentState.currentSession?.id || null);

      if (!stillInSameContext) {
        // User switched context - don't update UI, result is saved server-side
        // Query invalidation in useCreateRun will refresh session list
        console.log('Context switched during request, skipping UI update');
        setIsLoading(false);
        submittingRef.current = false;
        pendingRequestContextRef.current = null;
        return;
      }

      // Handle successful response
      if (run.status === 'COMPLETED') {
        // Add user message
        addMessage(userMessage);

        // Add assistant response
        if (run.assistant_message) {
          const assistantMessage: Message = {
            id: `${run.run_id}-assistant`,
            role: 'assistant',
            content: run.assistant_message,
            timestamp: new Date().toISOString(),
          };
          addMessage(assistantMessage);
        }

        // If this was a new session, select it only if we're still in the original context
        // (already verified above, but check again for new session case)
        if (!pendingRequestContextRef.current?.sessionId) {
          setCurrentSession({
            id: run.session_id,
            workspace_id: run.workspace_id,
            created_at: run.created_at.toString(),
            title: undefined,
          });
        }

        setInput(''); // Clear input only on success
        setIsLoading(false);
        submittingRef.current = false;
        pendingRequestContextRef.current = null;
        currentRunIdRef.current = null;
        setPendingRun(null); // Clear pending run on success
      } else if (run.status === 'FAILED') {
        // Run failed on server side
        setError(run.error || '处理失败，请重试');
        setIsLoading(false);
        submittingRef.current = false;
        pendingRequestContextRef.current = null;
        currentRunIdRef.current = null;
        setPendingRun(null); // Clear on definitive failure
      }

    } catch (error) {
      // Check context again - if switched, don't show error
      const currentState = useAppStore.getState();
      const stillInSameContext =
        pendingRequestContextRef.current?.workspaceId === currentState.currentWorkspace?.id &&
        pendingRequestContextRef.current?.sessionId === (currentState.currentSession?.id || null);

      if (!stillInSameContext) {
        console.log('Context switched during request error, skipping error display');
        setIsLoading(false);
        submittingRef.current = false;
        pendingRequestContextRef.current = null;
        currentRunIdRef.current = null;
        return;
      }

      // Distinguish between definitive rejection and unknown state
      const isStateUnknown = error instanceof ApiError && error.isStateUnknown;

      if (isStateUnknown) {
        // State unknown - keep lock and loading state to prevent blind retry
        // Show recovery UI to check request status
        setError(error instanceof Error ? error.message : '发送状态未知，正在尝试恢复…');
        // Keep submittingRef.current = true and isLoading = true
        // Keep currentRunIdRef for potential cancellation
        // pendingRun is already set, recovery component will use it
        // Input is preserved so user can copy it if needed
      } else {
        // Definitive rejection - unlock and allow retry
        setError(error instanceof Error ? error.message : '发送失败，请重试');
        setIsLoading(false);
        submittingRef.current = false;
        pendingRequestContextRef.current = null;
        currentRunIdRef.current = null;
        setPendingRun(null); // Clear on definitive failure
        // Input is preserved for retry
      }
    }
  };

  // Handle recovery success
  const handleRecoverySuccess = (assistantMessage: string, sessionId: string) => {
    // Check if we're still in the same context
    const stillInSameContext =
      pendingRun?.workspaceId === currentWorkspace?.id &&
      pendingRun?.sessionId === (currentSession?.id || null);

    if (!stillInSameContext) {
      console.log('Context switched during recovery, skipping UI update');
      setPendingRun(null);
      setIsLoading(false);
      submittingRef.current = false;
      return;
    }

    // Add user message if not already present
    if (pendingRun && !messages.some(m => m.content === pendingRun.userMessage)) {
      addMessage({
        id: `${pendingRun.runId}-user`,
        role: 'user',
        content: pendingRun.userMessage,
        timestamp: new Date(pendingRun.timestamp).toISOString(),
      });
    }

    // Add assistant message
    addMessage({
      id: `${pendingRun?.runId}-assistant`,
      role: 'assistant',
      content: assistantMessage,
      timestamp: new Date().toISOString(),
    });

    // If this was a new session, select it
    if (!pendingRun?.sessionId && sessionId) {
      setCurrentSession({
        id: sessionId,
        workspace_id: currentWorkspace!.id,
        created_at: new Date().toISOString(),
        title: undefined,
      });
    }

    setInput('');
    setError(null);
    setIsLoading(false);
    submittingRef.current = false;
    setPendingRun(null);
  };

  // Handle recovery failure
  const handleRecoveryFailure = (errorMsg: string) => {
    setError(errorMsg);
    setIsLoading(false);
    submittingRef.current = false;
    setPendingRun(null);
  };

  // Handle recovery dismiss
  const handleRecoveryDismiss = () => {
    setPendingRun(null);
    setIsLoading(false);
    submittingRef.current = false;
  };

  // Handle stop generation
  const handleStopGeneration = async () => {
    if (!currentRunIdRef.current || !currentWorkspace) return;

    try {
      await cancelRun.mutateAsync(currentRunIdRef.current);

      // Reset state
      setIsLoading(false);
      submittingRef.current = false;
      setPendingRun(null);
      currentRunIdRef.current = null;
      setError(null);
    } catch (error) {
      setError(error instanceof Error ? error.message : '取消失败');
    }
  };

  return (
    <div className="flex flex-col h-full">
      {/* Recovery bar - shows when checking request status */}
      {pendingRun && (
        <RequestRecovery
          workspaceId={pendingRun.workspaceId}
          runId={pendingRun.runId}
          userMessage={pendingRun.userMessage}
          onRecovered={handleRecoverySuccess}
          onFailed={handleRecoveryFailure}
          onDismiss={handleRecoveryDismiss}
        />
      )}

      {/* Status bar with stop button - show during normal request (not recovery) */}
      {isLoading && !pendingRun && (
        <div className="border-b p-2 bg-gray-50">
          <div className="max-w-[768px] mx-auto flex items-center justify-between">
            <RunStatus status="running" />
            <button
              onClick={handleStopGeneration}
              disabled={cancelRun.isPending}
              className="flex items-center gap-2 px-3 py-1.5 text-sm text-red-600 hover:text-red-700 hover:bg-red-50 rounded-lg transition-colors disabled:opacity-50"
              aria-label="停止生成"
            >
              <StopCircle size={16} />
              停止生成
            </button>
          </div>
        </div>
      )}

      {/* Top spacer for empty conversation centering */}
      {emptyConversation && <div className="flex-1" />}

      {/* Messages area */}
      <div ref={messagesContainerRef} className={`${emptyConversation ? (currentWorkspace ? 'relative -top-[16px]' : 'relative -top-[52px]') : 'flex-1 overflow-y-auto'} px-4 relative`}>
        {!currentWorkspace ? (
          <div className="text-center">
            <h2 className="text-2xl font-medium mb-3">今天想聊点什么？</h2>
            <p className="text-sm text-gray-500">选择一个工作空间以开始对话。</p>
          </div>
        ) : emptyConversation ? (
          <div className="text-center">
            <h2 className="text-2xl font-medium leading-7 mt-2">今天想聊点什么？</h2>
          </div>
        ) : history.isError && currentSession ? (
          <div role="alert" className="max-w-[768px] mx-auto pt-8 text-sm text-red-700">无法加载此会话。</div>
        ) : history.isLoading && currentSession ? (
          <div className="max-w-[768px] mx-auto pt-8 text-sm text-gray-500">正在加载会话…</div>
        ) : (
          <>
            <div className="max-w-[768px] mx-auto pt-8"><MessageList messages={messages} /><div ref={messagesEndRef} /></div>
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
        <form onSubmit={handleSubmit} className="flex items-center gap-2 min-h-[52px] rounded-[28px] border border-[#e8e8e8] bg-white px-[7px] shadow-[0_2px_12px_rgba(0,0,0,0.06)]">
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
            <button type="button" aria-label="添加上下文" aria-expanded={contextMenuOpen} disabled={isLoading || !currentWorkspace} onClick={() => setContextMenuOpen((open) => !open)} className="p-2 rounded-full hover:bg-[#f1f1f1] disabled:opacity-40"><Plus size={20} /></button>
            {contextMenuOpen && <div role="menu" className="absolute bottom-full left-0 mb-2 w-56 rounded-xl border border-[#e8e8e8] bg-white p-1.5 shadow-lg z-10">
              <button type="button" role="menuitem" onClick={async () => {
                try {
                  const text = await navigator.clipboard.readText();
                  setInput((previous) => previous + text);
                  inputRef.current?.focus();
                } catch { setError('无法读取剪贴板，请检查浏览器权限。'); }
                setContextMenuOpen(false);
              }} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"><Clipboard size={16} />粘贴剪贴板文本</button>
              <button type="button" role="menuitem" onClick={() => {
                if (currentWorkspace) setInput((previous) => previous + currentWorkspace.root_path);
                setContextMenuOpen(false);
                inputRef.current?.focus();
              }} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"><Folder size={16} />插入工作空间路径</button>
            </div>}
          </div>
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
            rows={1}
            placeholder={
              currentWorkspace
                ? '询问 CodeHarness'
                : '请先选择工作空间'
            }
            disabled={isLoading || !currentWorkspace}
            aria-label="Message"
            className="flex-1 min-w-0 px-2 py-3 bg-transparent outline-none text-[15px] leading-6 placeholder:text-[#999] disabled:cursor-not-allowed resize-none max-h-48"
          />
          {SpeechRecognition && <button type="button" onClick={toggleDictation} disabled={isLoading || !currentWorkspace} aria-label={isListening ? '停止语音输入' : '语音输入'} title={isListening ? '停止语音输入' : '语音输入（使用浏览器语音识别）'} className="p-2 rounded-full hover:bg-[#f1f1f1] disabled:opacity-40">
            {isListening ? <Square size={20} /> : <Mic size={20} />}
          </button>}
          <button
            type="submit"
            disabled={isLoading || !currentWorkspace || !input.trim()}
            aria-label="Send message"
            className="w-9 h-9 shrink-0 rounded-full bg-[#171717] text-white flex items-center justify-center disabled:bg-[#d7d7d7] disabled:cursor-not-allowed"
          >
            <ArrowUp size={20} />
          </button>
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
