import type { Message } from '../types';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Check, Copy, Volume2, Square, Share, MoreHorizontal } from 'lucide-react';
import { isValidElement, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import ProcessPanel from './ProcessPanel';
import PlanPanel from './PlanPanel';

interface MessageListProps {
  messages: Message[];
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const codeRef = useRef<HTMLPreElement>(null);
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'error'>('idle');
  const language = isValidElement<{ className?: string }>(children)
    ? children.props.className?.replace(/^language-/, '')
    : undefined;

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(codeRef.current?.textContent || '');
      setCopyState('copied');
    } catch {
      setCopyState('error');
    }
  };

  return (
    <div className="overflow-hidden rounded-xl bg-[#f4f4f4]">
      <div className="flex items-center justify-between px-4 py-2 text-xs text-[#666]">
        <span>{language || '代码'}</span>
        <button type="button" onClick={copyCode} className="flex items-center gap-1 rounded px-1 py-1 hover:bg-[#e7e7e7]" aria-label="复制代码">
          {copyState === 'copied' ? <Check size={14} /> : <Copy size={14} />}
          {copyState === 'copied' ? '已复制' : copyState === 'error' ? '无法复制' : '复制代码'}
        </button>
      </div>
      <pre ref={codeRef} className="!m-0 !rounded-none !pt-1">{children}</pre>
    </div>
  );
}

export default function MessageList({ messages }: MessageListProps) {
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [copyErrorId, setCopyErrorId] = useState<string | null>(null);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [shareState, setShareState] = useState<{ id: string; state: 'shared' | 'copied' | 'error' } | null>(null);
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [focusedMenuIndex, setFocusedMenuIndex] = useState<number>(0);
  const activeSpeech = useRef<SpeechSynthesisUtterance | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<{ [key: string]: HTMLButtonElement | null }>({});

  // Cleanup speech on unmount
  useEffect(() => () => {
    if (activeSpeech.current && 'speechSynthesis' in window) window.speechSynthesis.cancel();
  }, []);

  // Stop speech when switching messages
  useEffect(() => {
    if (speakingId && !messages.find(m => m.id === speakingId)) {
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      activeSpeech.current = null;
      setSpeakingId(null);
    }
  }, [messages, speakingId]);

  // Auto-clear copy success state
  useEffect(() => {
    if (copiedId) {
      const timer = setTimeout(() => setCopiedId(null), 2000);
      return () => clearTimeout(timer);
    }
  }, [copiedId]);

  // Auto-clear share state
  useEffect(() => {
    if (shareState) {
      const timer = setTimeout(() => setShareState(null), 2000);
      return () => clearTimeout(timer);
    }
  }, [shareState]);

  // Close menu on click outside
  useEffect(() => {
    if (!openMenuId) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpenMenuId(null);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [openMenuId]);

  // Close menu on Escape
  useEffect(() => {
    if (!openMenuId) return;
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpenMenuId(null);
        menuButtonRef.current[openMenuId]?.focus();
      }
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [openMenuId]);

  // Keyboard navigation in menu
  useEffect(() => {
    if (!openMenuId || !menuRef.current) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      const menuItems = Array.from(menuRef.current?.querySelectorAll('[role="menuitem"]') || []) as HTMLElement[];
      if (menuItems.length === 0) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        const nextIndex = (focusedMenuIndex + 1) % menuItems.length;
        setFocusedMenuIndex(nextIndex);
        menuItems[nextIndex]?.focus();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        const prevIndex = (focusedMenuIndex - 1 + menuItems.length) % menuItems.length;
        setFocusedMenuIndex(prevIndex);
        menuItems[prevIndex]?.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [openMenuId, focusedMenuIndex]);

  // Reset focus index when menu opens
  useEffect(() => {
    if (openMenuId) {
      setFocusedMenuIndex(0);
      // Focus first menu item
      setTimeout(() => {
        const menuItems = menuRef.current?.querySelectorAll('[role="menuitem"]');
        (menuItems?.[0] as HTMLElement)?.focus();
      }, 0);
    }
  }, [openMenuId]);

  const copyMessage = async (message: Message) => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.id);
      setCopyErrorId(null);
    } catch {
      setCopyErrorId(message.id);
    }
  };

  const shareMessage = async (message: Message) => {
    try {
      if (navigator.share) {
        await navigator.share({
          text: message.content,
        });
        setShareState({ id: message.id, state: 'shared' });
      } else {
        // Fallback to clipboard
        await navigator.clipboard.writeText(message.content);
        setShareState({ id: message.id, state: 'copied' });
      }
    } catch (error) {
      // User cancelled share (AbortError) - don't show error
      if (error instanceof Error && error.name !== 'AbortError') {
        setShareState({ id: message.id, state: 'error' });
      }
    }
  };

  const toggleSpeech = (message: Message) => {
    if (!('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    activeSpeech.current = null;
    if (speakingId === message.id) {
      setSpeakingId(null);
      return;
    }
    const utterance = new SpeechSynthesisUtterance(message.content);
    const finish = () => {
      if (activeSpeech.current === utterance) {
        activeSpeech.current = null;
        setSpeakingId(null);
      }
    };
    utterance.onend = finish;
    utterance.onerror = finish;
    setSpeakingId(message.id);
    activeSpeech.current = utterance;
    window.speechSynthesis.speak(utterance);
  };

  const stopSpeech = () => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      activeSpeech.current = null;
      setSpeakingId(null);
    }
  };

  const copyMarkdown = async (message: Message) => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopiedId(message.id);
      setCopyErrorId(null);
      setOpenMenuId(null);
      // Return focus to menu button after action
      menuButtonRef.current[message.id]?.focus();
    } catch {
      setCopyErrorId(message.id);
      setOpenMenuId(null);
      menuButtonRef.current[message.id]?.focus();
    }
  };
  if (messages.length === 0) {
    return (
      <div className="text-center text-gray-900 py-16">
        <p className="text-2xl font-semibold">有什么可以帮忙的？</p>
      </div>
    );
  }

  return (
    <div className="space-y-8 pb-8">
      {messages.map((message) => (
        <div
          key={message.id}
          className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
        >
          <div
            className={`${
              message.role === 'user'
                ? 'max-w-[80%] px-5 py-3 rounded-3xl bg-[#f1f1f1] text-[#171717] leading-6'
                : 'w-full text-[#171717]'
            }`}
          >
            {message.role === 'user' ? (
              <div className="text-[15px] whitespace-pre-wrap break-words">{message.content}</div>
            ) : (
              <>
                {message.role === 'assistant' && message.plan && (
                  <PlanPanel plan={message.plan} live={message.streaming} />
                )}
                {message.role === 'assistant' && message.process_steps && message.process_steps.length > 0 && (
                  <ProcessPanel
                    steps={message.process_steps}
                    streaming={message.streaming}
                  />
                )}
                {message.role === 'assistant' && ((message.process_steps && message.process_steps.length > 0) || message.cancelled) && message.content && (
                  <div className="mb-2 mt-5 flex items-center gap-2 text-xs font-medium tracking-wide text-[#8f8f8f]">
                    <span>回答</span>
                    {message.cancelled && (
                      <span className="rounded-full bg-[#f1f1f1] px-2 py-0.5 text-[11px] tracking-normal text-[#666]">
                        已取消
                      </span>
                    )}
                  </div>
                )}
                {message.content && (
                  <div className={`message-content break-words ${message.process_steps?.length ? 'mt-1' : ''}`}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]} components={{
                      pre: CodeBlock,
                      table: ({ children }) => <div className="overflow-x-auto"><table>{children}</table></div>,
                    }}>{message.content}</ReactMarkdown>
                  </div>
                )}
                {message.streaming && message.process_steps && message.process_steps.length > 0 && !message.content && (
                  <div className="mt-5 text-sm text-[#8f8f8f]">正在继续处理…</div>
                )}
                {message.cancelled && !message.content && (
                  <div className="mt-2 text-xs font-medium text-[#8f8f8f]">已取消</div>
                )}
              </>
            )}
            {message.tool_calls && message.tool_calls.length > 0 && (
              <div className="mt-2 text-sm opacity-75">
                <div className="font-semibold">Tool Calls:</div>
                {message.tool_calls.map((call) => (
                  <div key={call.id} className="ml-2 mt-1">
                    🔧 {call.name}
                  </div>
                ))}
              </div>
            )}
            {message.role === 'assistant' && message.content && !message.streaming && (
              <div className="mt-3 flex items-center gap-2 text-[#8f8f8f]">
                <button type="button" onClick={() => copyMessage(message)} aria-label={copiedId === message.id ? '已复制' : '复制消息'} title={copiedId === message.id ? '已复制' : '复制'} className="p-1 rounded-md hover:bg-[#ededed] hover:text-[#171717]">
                  {copiedId === message.id ? <Check size={16} /> : <Copy size={16} />}
                </button>
                {'speechSynthesis' in window && <button type="button" onClick={() => toggleSpeech(message)} aria-label={speakingId === message.id ? '停止朗读' : '朗读消息'} title={speakingId === message.id ? '停止朗读' : '朗读'} className="p-1 rounded-md hover:bg-[#ededed] hover:text-[#171717]">
                  {speakingId === message.id ? <Square size={15} /> : <Volume2 size={16} />}
                </button>}
                <button type="button" onClick={() => shareMessage(message)} aria-label="分享消息" title="分享" className="p-1 rounded-md hover:bg-[#ededed] hover:text-[#171717]">
                  {shareState?.id === message.id && shareState.state === 'shared' ? <Check size={16} /> : shareState?.id === message.id && shareState.state === 'copied' ? <Check size={16} /> : <Share size={16} />}
                </button>
                <div className="relative">
                  <button
                    ref={el => menuButtonRef.current[message.id] = el}
                    type="button"
                    onClick={() => setOpenMenuId(openMenuId === message.id ? null : message.id)}
                    aria-label="更多操作"
                    aria-expanded={openMenuId === message.id}
                    aria-haspopup="true"
                    title="更多"
                    className="p-1 rounded-md hover:bg-[#ededed] hover:text-[#171717]"
                  >
                    <MoreHorizontal size={16} />
                  </button>
                  {openMenuId === message.id && (
                    <div
                      ref={menuRef}
                      role="menu"
                      aria-label="消息操作菜单"
                      className="absolute left-0 top-full mt-1 bg-white rounded-lg shadow-lg border border-[#e5e5e5] py-1 min-w-[160px] z-10"
                    >
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => copyMarkdown(message)}
                        className="w-full px-4 py-2 text-left text-sm text-[#171717] hover:bg-[#f4f4f4] flex items-center gap-2"
                      >
                        <Copy size={14} />
                        复制原始 Markdown
                      </button>
                      {speakingId === message.id && (
                        <button
                          type="button"
                          role="menuitem"
                          onClick={() => {
                            stopSpeech();
                            setOpenMenuId(null);
                            menuButtonRef.current[message.id]?.focus();
                          }}
                          className="w-full px-4 py-2 text-left text-sm text-[#171717] hover:bg-[#f4f4f4] flex items-center gap-2"
                        >
                          <Square size={14} />
                          停止朗读
                        </button>
                      )}
                    </div>
                  )}
                </div>
                {copyErrorId === message.id && <span role="alert" className="text-xs text-red-700">无法复制</span>}
                {shareState?.id === message.id && shareState.state === 'shared' && <span role="status" className="text-xs text-[#171717]">已分享</span>}
                {shareState?.id === message.id && shareState.state === 'copied' && <span role="status" className="text-xs text-[#171717]">消息已复制</span>}
                {shareState?.id === message.id && shareState.state === 'error' && <span role="alert" className="text-xs text-red-700">无法分享</span>}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
