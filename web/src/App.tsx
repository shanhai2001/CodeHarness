import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Activity, Archive, Menu, X, PanelLeftClose, Home, Folder, Search, Share2, MoreHorizontal, Settings } from 'lucide-react';
import { useState, useRef, useEffect, useCallback } from 'react';
import { useAppStore } from './store';
import WorkspaceSelector from './components/WorkspaceSelector';
import ChatContainer from './components/ChatContainer';
import SearchDialog from './components/SearchDialog';
import SettingsDialog from './components/SettingsDialog';
import ObservabilityPage from './features/observability/ObservabilityPage';
import { applyTheme, getInitialTheme, type Theme } from './theme';
import { onBackendConnectionChange } from './services/connection';

const queryClient = new QueryClient();

function AppContent() {
  const { isSidebarOpen, toggleSidebar, error, setError, currentWorkspace, currentSession, setCurrentWorkspace, setCurrentSession, clearMessages, messages } = useAppStore();
  const [searchOpen, setSearchOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsSection, setSettingsSection] = useState<'general' | 'providers' | 'memory' | 'skills' | 'mcp'>('general');
  const [archiveMode, setArchiveMode] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [observabilityOpen, setObservabilityOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const [copyStatus, setCopyStatus] = useState<'success' | 'error' | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const settingsButtonRef = useRef<HTMLButtonElement>(null);
  const settingsMenuButtonRef = useRef<HTMLButtonElement>(null);
  const observabilityButtonRef = useRef<HTMLButtonElement>(null);
  const settingsTriggerRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!menuOpen) return;
    const handleClickOutside = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuOpen(false);
        menuRef.current?.querySelector('button')?.focus();
      }
    };
    document.addEventListener('pointerdown', handleClickOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('pointerdown', handleClickOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [menuOpen]);

  useEffect(() => {
    if (!copyStatus) return;
    const timer = setTimeout(() => setCopyStatus(null), 3000);
    return () => clearTimeout(timer);
  }, [copyStatus]);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  useEffect(() => onBackendConnectionChange(() => {
    setCurrentWorkspace(null);
    setCurrentSession(null);
    clearMessages();
    queryClient.clear();
    setArchiveMode(false);
    setMenuOpen(false);
    setObservabilityOpen(false);
    setError(null);
  }), [clearMessages, setCurrentSession, setCurrentWorkspace, setError]);

  const copyConversation = async () => {
    setCopyStatus(null);
    try {
      const text = messages.map(m => `${m.role === 'user' ? 'user' : m.role === 'assistant' ? 'assistant' : 'tool'}: ${m.content}`).join('\n\n');
      await navigator.clipboard.writeText(text);
      setCopyStatus('success');
      setMenuOpen(false);
    } catch {
      setCopyStatus('error');
    }
  };

  const handleNewChat = () => {
    setCurrentWorkspace(null);
    setCurrentSession(null);
    clearMessages();
    setArchiveMode(false);
    if (!isSidebarOpen) toggleSidebar();
    setMenuOpen(false);
  };

  const openSettings = (trigger: HTMLElement, section: typeof settingsSection = 'general') => {
    settingsTriggerRef.current = trigger;
    setSettingsSection(section);
    setSettingsOpen(true);
  };

  const closeSettings = () => {
    const returnFocus = settingsTriggerRef.current?.isConnected
      ? settingsTriggerRef.current
      : settingsMenuButtonRef.current?.offsetParent
        ? settingsMenuButtonRef.current
        : settingsButtonRef.current;
    setSettingsOpen(false);
    requestAnimationFrame(() => {
      returnFocus?.focus();
      settingsTriggerRef.current = null;
    });
  };

  const toggleArchiveMode = () => {
    if (!archiveMode && !isSidebarOpen) toggleSidebar();
    setArchiveMode((open) => !open);
  };

  const openObservability = useCallback(() => {
    setObservabilityOpen(true);
    setMenuOpen(false);
  }, []);

  const closeObservability = useCallback(() => {
    setObservabilityOpen(false);
    requestAnimationFrame(() => observabilityButtonRef.current?.focus());
  }, []);

  return (
    <div className="relative flex h-screen bg-[#fcfcfc] text-[#171717]">
      <div className="hidden sm:flex w-[52px] shrink-0 flex-col items-center justify-between border-r border-[#ececec] py-3 bg-[#f9f9f9]">
        <div className="flex flex-col items-center gap-3">
          <button onClick={() => { setCurrentWorkspace(null); setCurrentSession(null); clearMessages(); setArchiveMode(false); if (!isSidebarOpen) toggleSidebar(); }} aria-label="新聊天" title="新聊天" className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#eaeaea] text-[#171717] transition-colors"><Home size={19} fill="currentColor" /></button>
          <button onClick={toggleArchiveMode} aria-label={archiveMode ? '退出归档' : '查看归档'} title={archiveMode ? '退出归档' : '归档'} aria-pressed={archiveMode} className={`flex h-9 w-9 items-center justify-center rounded-xl transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${archiveMode ? 'bg-[#e4e4e4] text-[#171717]' : 'text-[#666] hover:bg-[#ececec] hover:text-[#171717]'}`}>
            <Archive size={18} />
          </button>
          <button ref={observabilityButtonRef} type="button" onClick={openObservability} aria-label="打开 Agent 监控" title="Agent 监控" className="flex h-9 w-9 items-center justify-center rounded-xl text-[#666] transition-colors hover:bg-[#ececec] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]">
            <Activity size={18} />
          </button>
        </div>
        <div className="flex flex-col items-center gap-2">
          <button ref={settingsButtonRef} onClick={(event) => openSettings(event.currentTarget)} aria-label="设置" title="设置" aria-haspopup="dialog" aria-expanded={settingsOpen} className="flex h-9 w-9 items-center justify-center rounded-xl text-[#666] transition-colors hover:bg-[#ececec] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]">
            <Settings size={18} />
          </button>
          <div className="h-8 w-8 rounded-full bg-[#e5e5e5] flex items-center justify-center text-xs font-medium" aria-label="CodeHarness">CH</div>
        </div>
      </div>
      {searchOpen && <SearchDialog onClose={() => setSearchOpen(false)} />}
      {settingsOpen && <SettingsDialog onClose={closeSettings} theme={theme} onThemeChange={setTheme} workspaceId={currentWorkspace?.id} initialSection={settingsSection} />}
      {observabilityOpen && (
        <ObservabilityPage
          workspaceId={currentWorkspace?.id}
          workspaceName={currentWorkspace?.name}
          onClose={closeObservability}
        />
      )}
      {/* Left Sidebar */}
      {isSidebarOpen && <button aria-label="Close sidebar" onClick={toggleSidebar} className="fixed inset-0 bg-black/30 z-20 sm:hidden" />}
      <div
        className={`${
          isSidebarOpen ? 'w-[288px]' : 'w-0'
        } fixed inset-y-0 left-0 z-30 sm:relative transition-all duration-300 overflow-hidden bg-[#f9f9f9] border-r border-[#ececec] shrink-0`}
      >
        <div className="h-full flex flex-col">
          <div className="h-[52px] px-4 flex items-center justify-between shrink-0">
            <h2 className="text-lg font-semibold tracking-tight">CodeHarness</h2>
            <div className="flex items-center gap-1">
              <button onClick={() => setSearchOpen(true)} aria-label="搜索工作空间和会话" aria-haspopup="dialog" aria-expanded={searchOpen} className="p-2 rounded-lg hover:bg-gray-200 transition-colors"><Search size={18} /></button>
              <button onClick={toggleSidebar} aria-label="Close sidebar" className="p-2 rounded-lg hover:bg-gray-200 transition-colors"><PanelLeftClose size={18} /></button>
            </div>
          </div>
          <div className="flex-1 overflow-y-auto">
            <WorkspaceSelector archiveMode={archiveMode} onExitArchive={() => setArchiveMode(false)} />
          </div>
        </div>
      </div>

      {/* Main Chat Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Header */}
        <div className="h-[52px] pl-4 pr-2 flex items-center justify-between shrink-0">
          {!isSidebarOpen && <button
            onClick={toggleSidebar}
            aria-label="Open sidebar"
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <Menu size={20} />
          </button>}
          <div className="flex-1 px-2 flex items-center gap-3 min-w-0">
            {currentWorkspace && <Folder size={18} className="shrink-0 text-[#8f8f8f]" />}
            <h1 className="text-sm font-semibold truncate">{currentSession?.title || currentWorkspace?.name}</h1>
          </div>
          <div className="flex items-center gap-2">
            <div ref={menuRef} className="relative" onKeyDown={(event) => {
              if (event.key === 'Escape') {
                setMenuOpen(false);
                event.currentTarget.querySelector('button')?.focus();
              }
              if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role=menuitem]'));
                if (!items.length) return;
                event.preventDefault();
                const index = items.indexOf(document.activeElement as HTMLButtonElement);
                const next = event.key === 'ArrowDown' ? (index + 1) % items.length : (index <= 0 ? items.length - 1 : index - 1);
                items[next].focus();
              }
            }}>
              <button
                ref={settingsMenuButtonRef}
                onClick={() => setMenuOpen(!menuOpen)}
                aria-label="更多选项"
                aria-expanded={menuOpen}
                aria-haspopup="menu"
                className="w-9 h-9 flex items-center justify-center hover:bg-gray-100 rounded-lg transition-colors text-[#8f8f8f] hover:text-[#171717]"
              >
                <MoreHorizontal size={18} />
              </button>
              {menuOpen && (
                <div role="menu" className="absolute top-full right-0 mt-1 w-48 rounded-xl border border-[#e8e8e8] bg-white p-1.5 shadow-lg z-10">
                  <button
                    type="button"
                    role="menuitem"
                    onClick={handleNewChat}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"
                  >
                    <Home size={16} />
                    新聊天
                  </button>
                  {messages.length > 0 && (
                    <button
                      type="button"
                      role="menuitem"
                      onClick={copyConversation}
                      className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"
                    >
                      <Share2 size={16} />
                      复制对话文本
                    </button>
                  )}
                  <button
                    type="button"
                    role="menuitem"
                    onClick={openObservability}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"
                  >
                    <Activity size={16} />
                    Agent 监控
                  </button>
                  <button
                    type="button"
                    role="menuitem"
                    onClick={(event) => {
                      openSettings(event.currentTarget);
                      setMenuOpen(false);
                    }}
                    className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#f1f1f1]"
                  >
                    <Settings size={16} />
                    设置
                  </button>
                </div>
              )}
            </div>
            {messages.length > 0 && (
              <button
                onClick={copyConversation}
                aria-label="复制对话文本"
                title="复制对话文本"
                className="w-9 h-9 flex items-center justify-center hover:bg-gray-100 rounded-lg transition-colors text-[#8f8f8f] hover:text-[#171717]"
              >
                <Share2 size={18} />
              </button>
            )}
          </div>
        </div>

        {copyStatus && (
          <div
            role="status"
            aria-live="polite"
            className={`border-b p-3 flex items-center justify-between ${
              copyStatus === 'success'
                ? 'bg-green-50 border-green-200'
                : 'bg-red-50 border-red-200'
            }`}
          >
            <span className={`text-sm ${copyStatus === 'success' ? 'text-green-800' : 'text-red-800'}`}>
              {copyStatus === 'success' ? '对话已复制' : '复制失败'}
            </span>
            <button
              onClick={() => setCopyStatus(null)}
              className={copyStatus === 'success' ? 'text-green-600 hover:text-green-800' : 'text-red-600 hover:text-red-800'}
              aria-label="关闭"
            >
              <X size={16} />
            </button>
          </div>
        )}

        {error && (
          <div className="bg-red-50 border-b border-red-200 p-3 flex items-center justify-between">
            <span className="text-red-800 text-sm">{error}</span>
            <button
              onClick={() => setError(null)}
              className="text-red-600 hover:text-red-800"
            >
              <X size={16} />
            </button>
          </div>
        )}

        {/* Chat Container */}
        <div className="flex-1 min-h-0">
          <ChatContainer onOpenMcp={() => openSettings(settingsButtonRef.current || document.body, 'mcp')} />
        </div>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AppContent />
    </QueryClientProvider>
  );
}
