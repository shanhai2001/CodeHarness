import { Plus, PenSquare, Pin, PinOff, Pencil, Check, Archive, ArchiveRestore, FolderOpen } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { useAppStore } from '../store';
import {
  useArchivedSessions,
  useArchivedWorkspaces,
  useCreateWorkspace,
  useRecentSessions,
  useRenameSession,
  useSessions,
  useSetSessionArchive,
  useSetWorkspaceArchive,
  useWorkspaces,
} from '../hooks/useApi';
import type { Session, Workspace } from '../types';
import WorkspaceCard from './WorkspaceCard';
import DirectoryPicker from './DirectoryPicker';

const WORKSPACE_SESSION_LIMIT = 1000;

function WorkspaceSessionList({
  workspaceId,
  renderSession,
}: {
  workspaceId: string;
  renderSession: (session: Session) => ReactNode;
}) {
  const { data: sessions = [], isLoading, isError } = useSessions(workspaceId, WORKSPACE_SESSION_LIMIT);

  return (
    <div id={`workspace-sessions-${workspaceId}`} className="ml-7 space-y-1 border-l border-[#e4e4e4] py-1 pl-2">
      {isLoading ? (
        <p className="px-2 py-2 text-sm text-gray-500">正在加载会话…</p>
      ) : isError ? (
        <p role="alert" className="px-2 py-2 text-sm text-red-700">无法加载空间会话。</p>
      ) : sessions.length === 0 ? (
        <p className="px-2 py-2 text-sm text-gray-500">此空间暂无会话</p>
      ) : (
        sessions.map(renderSession)
      )}
    </div>
  );
}

export default function WorkspaceSelector({
  archiveMode,
  onExitArchive,
}: {
  archiveMode: boolean;
  onExitArchive: () => void;
}) {
  const {
    currentWorkspace,
    currentSession,
    setCurrentWorkspace,
    setCurrentSession,
    clearMessages,
    isSidebarOpen,
    toggleSidebar,
  } = useAppStore();

  const { data: workspaces = [], isLoading: loadingWorkspaces, isError: workspacesError } = useWorkspaces();
  const {
    data: archivedWorkspaces = [],
    isLoading: archivedWorkspacesLoading,
    isError: archivedWorkspacesError,
  } = useArchivedWorkspaces(archiveMode);
  const {
    data: archivedSessions = [],
    isLoading: archivedSessionsLoading,
    isError: archivedSessionsError,
  } = useArchivedSessions(archiveMode);
  const createWorkspace = useCreateWorkspace();
  const [showCreateDialog, setShowCreateDialog] = useState(false);
  const [showDirectoryPicker, setShowDirectoryPicker] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState('');
  const [newWorkspacePath, setNewWorkspacePath] = useState('');
  const [createError, setCreateError] = useState('');
  const [pinError, setPinError] = useState('');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameTitle, setRenameTitle] = useState('');
  const [renameError, setRenameError] = useState('');
  const [archiveError, setArchiveError] = useState('');
  const [workspaceActionError, setWorkspaceActionError] = useState('');
  const [expandedWorkspaceIds, setExpandedWorkspaceIds] = useState<Set<string>>(() => new Set());
  const [pinnedWorkspaceIds, setPinnedWorkspaceIds] = useState<string[]>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem('codeharness:pinned-workspaces') || '[]');
      return Array.isArray(stored) ? stored.filter((item): item is string => typeof item === 'string') : [];
    } catch {
      return [];
    }
  });
  const renameSession = useRenameSession();
  const archiveSession = useSetSessionArchive();
  const archiveWorkspace = useSetWorkspaceArchive();
  const [pinnedSessions, setPinnedSessions] = useState<string[]>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem('codeharness:pinned-sessions') || '[]');
      return Array.isArray(stored) ? stored.filter((item): item is string => typeof item === 'string') : [];
    } catch {
      return [];
    }
  });
  const createButtonRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (!showCreateDialog) return;
    const button = createButtonRef.current;
    return () => button?.focus();
  }, [showCreateDialog]);

  const { data: allSessions = [], isLoading: sessionsLoading, isError: sessionsError } = useRecentSessions();
  const pinnedWorkspaceSet = new Set(pinnedWorkspaceIds);
  const visibleWorkspaces = [...workspaces].sort(
    (left, right) => Number(pinnedWorkspaceSet.has(right.id)) - Number(pinnedWorkspaceSet.has(left.id)),
  );
  const pinned = allSessions.filter((session) => pinnedSessions.includes(session.id));
  const findWorkspace = (workspaceId: string | null) => (
    workspaces.find((workspace) => workspace.id === workspaceId)
    || archivedWorkspaces.find((workspace) => workspace.id === workspaceId)
    || null
  );

  const togglePinned = (sessionId: string) => {
    const next = pinnedSessions.includes(sessionId)
      ? pinnedSessions.filter((item) => item !== sessionId)
      : [...pinnedSessions, sessionId];
    setPinnedSessions(next);
    try {
      localStorage.setItem('codeharness:pinned-sessions', JSON.stringify(next));
      setPinError('');
    } catch {
      setPinError('无法保存置顶状态，刷新后可能丢失。');
    }
  };

  const updateArchive = async (workspaceId: string, sessionId: string, archived: boolean) => {
    try {
      await archiveSession.mutateAsync({ workspaceId, sessionId, archived });
      const state = useAppStore.getState();
      if (archived && (state.currentWorkspace?.id || '-') === workspaceId && state.currentSession?.id === sessionId) {
        state.setCurrentSession(null);
        state.clearMessages();
      }
      setArchiveError('');
    } catch { setArchiveError('无法更新会话归档状态。'); }
  };

  const renderSession = (session: Session) => {
    const isPinned = pinnedSessions.includes(session.id);
    if (renamingId === session.id) {
      return <form key={session.id} onSubmit={async (event) => {
        event.preventDefault();
        const title = renameTitle.trim();
        if (!title || renameSession.isPending) { setRenameError('请输入会话名称。'); return; }
        try {
          const updated = await renameSession.mutateAsync({ workspaceId: session.workspace_id || '-', sessionId: session.id, title });
          const state = useAppStore.getState();
          if ((state.currentWorkspace?.id || null) === updated.workspace_id && state.currentSession?.id === updated.id) state.setCurrentSession(updated);
          setRenamingId(null);
          setRenameError('');
        } catch { setRenameError('重命名失败，请重试。'); }
      }} className="flex items-center gap-1 px-1 py-1">
        <input autoFocus aria-label="会话名称" maxLength={200} value={renameTitle} onChange={(event) => setRenameTitle(event.target.value)} onKeyDown={(event) => { if (event.key === 'Escape') { setRenamingId(null); setRenameError(''); } }} className="min-w-0 flex-1 rounded-md border border-gray-400 px-2 py-1 text-sm" />
        <button type="submit" disabled={renameSession.isPending} aria-label="保存会话名称" className="p-1.5 rounded-md hover:bg-gray-200"><Check size={15} /></button>
      </form>;
    }
    return (
      <div key={session.id} className={`group flex items-center rounded-lg hover:bg-[#ececec] ${currentSession?.id === session.id ? 'bg-[#ececec]' : ''}`}>
        <button onClick={() => handleSessionChange(session)} className="min-w-0 flex-1 px-2 py-2 text-left text-sm truncate">
          {session.title || '未命名会话'}
        </button>
        <button onClick={() => { setRenamingId(session.id); setRenameTitle(session.title || ''); setRenameError(''); }} aria-label="重命名会话" title="重命名" className="p-1.5 rounded-md text-gray-500 hover:bg-gray-300 focus:opacity-100 sm:opacity-0 sm:group-hover:opacity-100"><Pencil size={15} /></button>
        <button onClick={() => void updateArchive(session.workspace_id || '-', session.id, true)} disabled={archiveSession.isPending} aria-label="归档会话" title="归档" className="p-1.5 rounded-md text-gray-500 hover:bg-gray-300 focus:opacity-100 sm:opacity-0 sm:group-hover:opacity-100"><Archive size={15} /></button>
        <button onClick={() => togglePinned(session.id)} aria-label={isPinned ? '取消置顶会话' : '置顶会话'} title={isPinned ? '取消置顶' : '置顶'} className="mr-1 p-1.5 rounded-md text-gray-500 hover:bg-gray-300 focus:opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
          {isPinned ? <PinOff size={15} /> : <Pin size={15} />}
        </button>
      </div>
    );
  };

  const renderArchivedWorkspaceSession = (session: Session) => (
    <div key={session.id} className={`group flex items-center rounded-lg hover:bg-[#ececec] ${currentSession?.id === session.id ? 'bg-[#ececec]' : ''}`}>
      <button
        type="button"
        onClick={() => handleSessionChange(session)}
        className="min-w-0 flex-1 truncate px-2 py-2 text-left text-sm"
      >
        {session.title || '未命名会话'}
      </button>
    </div>
  );

  const renderArchivedSession = (session: Session) => {
    const isRestoring = archiveSession.isPending
      && archiveSession.variables?.sessionId === session.id
      && archiveSession.variables?.archived === false;
    const workspaceName = findWorkspace(session.workspace_id)?.name || session.workspace_id || '未知工作空间';

    return (
      <div key={session.id} className={`group flex items-center rounded-lg hover:bg-[#ececec] ${currentSession?.id === session.id ? 'bg-[#ececec]' : ''}`}>
        <button
          type="button"
          onClick={() => handleSessionChange(session)}
          className="min-w-0 flex-1 px-2 py-2 text-left"
        >
          <span className="block truncate text-sm">{session.title || '未命名会话'}</span>
          <span className="block truncate text-xs text-[#8f8f8f]">{workspaceName}</span>
        </button>
        <button
          type="button"
          onClick={() => void updateArchive(session.workspace_id || '-', session.id, false)}
          disabled={isRestoring}
          aria-label={`恢复对话 ${session.title || '未命名会话'}`}
          title="恢复对话"
          className="mr-1 rounded-md p-1.5 text-gray-500 hover:bg-gray-300 focus:opacity-100 disabled:opacity-40 sm:opacity-0 sm:group-hover:opacity-100"
        >
          <ArchiveRestore size={15} />
        </button>
      </div>
    );
  };

  const toggleExpanded = (workspaceId: string) => {
    const isExpanding = !expandedWorkspaceIds.has(workspaceId);
    setExpandedWorkspaceIds((previous) => {
      const next = new Set(previous);
      if (isExpanding) next.add(workspaceId);
      else next.delete(workspaceId);
      return next;
    });
    return isExpanding;
  };

  const handleWorkspaceToggle = (workspaceId: string) => {
    const workspace = workspaces.find((w) => w.id === workspaceId);
    if (!workspace) return;

    const isExpanding = toggleExpanded(workspaceId);

    if (isExpanding && !currentSession && currentWorkspace?.id !== workspaceId) {
      setCurrentWorkspace(workspace);
      setCurrentSession(null);
      clearMessages();
    }
  };

  const toggleWorkspacePinned = (workspaceId: string) => {
    const next = pinnedWorkspaceIds.includes(workspaceId)
      ? pinnedWorkspaceIds.filter((id) => id !== workspaceId)
      : [...pinnedWorkspaceIds, workspaceId];
    setPinnedWorkspaceIds(next);
    try {
      localStorage.setItem('codeharness:pinned-workspaces', JSON.stringify(next));
      setWorkspaceActionError('');
    } catch {
      setWorkspaceActionError('无法保存工作空间置顶状态，刷新后可能丢失。');
    }
  };

  const handleWorkspaceNewChat = (workspace: Workspace) => {
    setCurrentWorkspace(workspace);
    setCurrentSession(null);
    clearMessages();
    if (isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) toggleSidebar();
  };

  const handleWorkspaceArchive = async (workspaceId: string) => {
    try {
      await archiveWorkspace.mutateAsync({ workspaceId, archived: true });
      setExpandedWorkspaceIds((previous) => {
        if (!previous.has(workspaceId)) return previous;
        const next = new Set(previous);
        next.delete(workspaceId);
        return next;
      });
      if (pinnedWorkspaceIds.includes(workspaceId)) {
        setPinnedWorkspaceIds(pinnedWorkspaceIds.filter((id) => id !== workspaceId));
      }
      setWorkspaceActionError('');
    } catch {
      setWorkspaceActionError('无法归档工作空间。');
    }
  };

  const handleWorkspaceRestore = async (workspaceId: string) => {
    try {
      await archiveWorkspace.mutateAsync({ workspaceId, archived: false });
      setWorkspaceActionError('');
    } catch {
      setWorkspaceActionError('无法恢复工作空间。');
    }
  };

  const handleSessionChange = (session: Session) => {
    const workspace = findWorkspace(session.workspace_id);
    if (session.workspace_id && !workspace) return;
    setCurrentWorkspace(workspace || null);
    setCurrentSession(session);
    clearMessages();
    if (isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) toggleSidebar();
  };

  const handleNewSession = () => {
    if (archiveMode) onExitArchive();
    setCurrentWorkspace(null);
    setCurrentSession(null);
    clearMessages();
  };

  const closeCreateDialog = () => {
    if (createWorkspace.isPending) return;
    setShowCreateDialog(false);
    setNewWorkspaceName('');
    setNewWorkspacePath('');
    setCreateError('');
  };

  const handleCreateWorkspace = async () => {
    if (!newWorkspacePath.trim()) {
      setCreateError('请输入工作空间根目录。');
      return;
    }

    try {
      await createWorkspace.mutateAsync({
        name: newWorkspaceName.trim(),
        root_path: newWorkspacePath.trim(),
        permission_mode: 'read-only',
      });
      setShowCreateDialog(false);
      setNewWorkspaceName('');
      setNewWorkspacePath('');
      setCreateError('');
    } catch (error) {
      setCreateError('创建工作空间失败：' + (error as Error).message);
    }
  };

  return (
    <div className="px-2 pb-4 space-y-6">
      <button onClick={handleNewSession} className="w-full flex items-center gap-3 px-2 py-2 text-sm rounded-lg hover:bg-[#ececec]">
        <PenSquare size={17} /> 新聊天
      </button>

      {pinError && <div role="alert" className="px-2 text-xs text-red-700">{pinError}</div>}
      {renameError && <div role="alert" className="px-2 text-xs text-red-700">{renameError}</div>}
      {archiveError && <div role="alert" className="px-2 text-xs text-red-700">{archiveError}</div>}
      {workspaceActionError && <div role="alert" className="px-2 text-xs text-red-700">{workspaceActionError}</div>}

      {archiveMode && (
        <div className="flex items-center justify-between gap-2 rounded-xl bg-[#efefed] px-2.5 py-2">
          <span className="flex items-center gap-2 text-xs font-medium text-[#555]">
            <Archive size={14} aria-hidden="true" />
            归档视图
          </span>
          <button
            type="button"
            onClick={onExitArchive}
            className="rounded-md px-2 py-1 text-xs text-[#666] hover:bg-white hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"
          >
            返回
          </button>
        </div>
      )}

      {!archiveMode && pinned.length > 0 && (
        <div>
          <div className="text-xs font-medium mb-2 px-2 text-[#8f8f8f]">置顶</div>
          {sessionsLoading ? (
            <div className="text-sm text-gray-500 text-center py-4">
              正在加载会话…
            </div>
          ) : sessionsError ? (
            <div role="alert" className="text-sm text-red-700 px-2 py-4">无法加载会话。</div>
          ) : (
            <div className="space-y-1">
              {pinned.map(renderSession)}
            </div>
          )}
        </div>
      )}

      {archiveMode ? (
        <section aria-labelledby="archived-workspaces-heading">
          <div className="mb-2 flex items-center justify-between gap-2 px-2">
            <h2 id="archived-workspaces-heading" className="text-xs font-medium text-[#8f8f8f]">
              已归档工作空间
            </h2>
            {!archivedWorkspacesLoading && !archivedWorkspacesError && (
              <span className="text-xs tabular-nums text-[#a0a0a0]">{archivedWorkspaces.length}</span>
            )}
          </div>

          {archivedWorkspacesLoading ? (
            <div className="text-center text-sm text-gray-500 py-4">正在加载已归档工作空间…</div>
          ) : archivedWorkspacesError ? (
            <div role="alert" className="px-2 py-4 text-sm text-red-700">无法加载已归档工作空间。</div>
          ) : archivedWorkspaces.length === 0 ? (
            <div className="text-center text-sm text-gray-500 py-4">暂无已归档工作空间</div>
          ) : (
            <div className="space-y-0.5">
              {archivedWorkspaces.map((workspace) => {
                const isExpanded = expandedWorkspaceIds.has(workspace.id);
                return (
                  <div key={workspace.id}>
                    <WorkspaceCard
                      workspace={workspace}
                      onToggle={() => { toggleExpanded(workspace.id); }}
                      onRestore={() => void handleWorkspaceRestore(workspace.id)}
                      isSelected={currentWorkspace?.id === workspace.id}
                      isExpanded={isExpanded}
                      isArchived
                      isRestoring={archiveWorkspace.isPending
                        && archiveWorkspace.variables?.workspaceId === workspace.id
                        && archiveWorkspace.variables?.archived === false}
                    />
                    {isExpanded && (
                      <WorkspaceSessionList
                        workspaceId={workspace.id}
                        renderSession={renderArchivedWorkspaceSession}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      ) : (
        <div>
          <div className="flex items-center justify-between px-2 mb-2">
            <label className="block text-xs font-medium text-[#8f8f8f]">
              工作空间
            </label>
            <button
              ref={createButtonRef}
              className="p-1.5 text-gray-600 hover:bg-gray-200 rounded-lg"
              title="创建工作空间"
              aria-label="创建工作空间"
              onClick={() => setShowCreateDialog(true)}
            >
              <Plus size={18} />
            </button>
          </div>

          {loadingWorkspaces ? (
            <div className="text-sm text-gray-500 text-center py-4">
              正在加载工作空间…
            </div>
          ) : workspacesError ? (
            <div role="alert" className="text-sm text-red-700 px-2 py-4">无法加载工作空间。</div>
          ) : visibleWorkspaces.length === 0 ? (
            <div className="text-sm text-gray-500 text-center py-4">
              暂无工作空间
            </div>
          ) : (
            <div className="space-y-0.5">
              {visibleWorkspaces.map((workspace) => {
                const isExpanded = expandedWorkspaceIds.has(workspace.id);
                return (
                  <div key={workspace.id}>
                    <WorkspaceCard
                      workspace={workspace}
                      onToggle={() => handleWorkspaceToggle(workspace.id)}
                      onPin={() => toggleWorkspacePinned(workspace.id)}
                      onArchive={() => void handleWorkspaceArchive(workspace.id)}
                      onNewChat={() => handleWorkspaceNewChat(workspace)}
                      isSelected={currentWorkspace?.id === workspace.id}
                      isExpanded={isExpanded}
                      isPinned={pinnedWorkspaceSet.has(workspace.id)}
                      isArchiving={archiveWorkspace.isPending && archiveWorkspace.variables?.workspaceId === workspace.id}
                    />
                    {isExpanded && (
                      <WorkspaceSessionList
                        workspaceId={workspace.id}
                        renderSession={renderSession}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {archiveMode ? (
        <section aria-labelledby="archived-sessions-heading">
          <div className="flex items-center justify-between gap-2 px-2 mb-2">
            <h2 id="archived-sessions-heading" className="min-w-0 truncate text-xs font-medium text-[#8f8f8f]">
              已归档会话
            </h2>
            {!archivedSessionsLoading && !archivedSessionsError && (
              <span className="shrink-0 text-xs tabular-nums text-[#a0a0a0]" aria-label={`${archivedSessions.length} 个已归档会话`}>
                {archivedSessions.length}
              </span>
            )}
          </div>
          {archivedSessionsLoading ? (
            <div className="text-sm text-gray-500 text-center py-4">正在加载已归档会话…</div>
          ) : archivedSessionsError ? (
            <div role="alert" className="px-2 py-4 text-sm text-red-700">无法加载已归档会话。</div>
          ) : (
            <div className="space-y-1">
              {archivedSessions.map(renderArchivedSession)}
              {archivedSessions.length === 0 && (
                <div className="text-sm text-gray-500 text-center py-4">暂无已归档会话</div>
              )}
            </div>
          )}
        </section>
      ) : (
        <section aria-labelledby="sidebar-sessions-heading">
          <div className="flex items-center justify-between gap-2 px-2 mb-2">
            <h2 id="sidebar-sessions-heading" className="min-w-0 truncate text-xs font-medium text-[#8f8f8f]">
              所有会话
            </h2>
            {!sessionsLoading && !sessionsError && (
              <span className="shrink-0 text-xs tabular-nums text-[#a0a0a0]" aria-label={`${allSessions.length} 个会话`}>
                {allSessions.length}
              </span>
            )}
          </div>
          {sessionsLoading ? (
            <div className="text-sm text-gray-500 text-center py-4">
              正在加载会话…
            </div>
          ) : sessionsError ? (
            <div role="alert" className="text-sm text-red-700 px-2 py-4">
              无法加载会话。
            </div>
          ) : (
            <div className="space-y-1">
              {allSessions.map(renderSession)}
              {allSessions.length === 0 && (
                <div className="text-sm text-gray-500 text-center py-4">
                  暂无会话
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Create workspace dialog */}
      {showCreateDialog && (
        <div className="fixed inset-0 bg-black bg-opacity-40 flex items-center justify-center z-50" onKeyDown={(event) => {
          if (event.key === 'Escape') closeCreateDialog();
          if (event.key !== 'Tab') return;
          const focusable = dialogRef.current?.querySelectorAll<HTMLElement>('input:not(:disabled), button:not(:disabled)');
          if (!focusable?.length) return;
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
          if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
        }}>
          <form ref={dialogRef} onSubmit={(event) => { event.preventDefault(); if (!createWorkspace.isPending) void handleCreateWorkspace(); }} role="dialog" aria-modal="true" aria-labelledby="create-workspace-title" className="bg-white rounded-2xl p-6 max-w-md w-full mx-4 shadow-xl">
            <h3 id="create-workspace-title" className="text-lg font-semibold mb-4">创建工作空间</h3>

            <div className="space-y-4">
              <div>
                <label htmlFor="workspace-name" className="block text-sm font-medium text-gray-700 mb-1">
                  工作空间名称（可选）
                </label>
                <input
                  type="text"
                  id="workspace-name"
                  autoFocus
                  value={newWorkspaceName}
                  onChange={(e) => setNewWorkspaceName(e.target.value)}
                  placeholder="默认使用文件夹名称"
                  className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                />
              </div>

              <div>
                <label htmlFor="workspace-path" className="block text-sm font-medium text-gray-700 mb-1">
                  根目录
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    id="workspace-path"
                    value={newWorkspacePath}
                    onChange={(e) => setNewWorkspacePath(e.target.value)}
                    placeholder="/path/to/project"
                    className="flex-1 px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent"
                  />
                  <button
                    type="button"
                    onClick={() => setShowDirectoryPicker(true)}
                    className="px-3 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 flex items-center gap-2"
                    aria-label="浏览目录"
                  >
                    <FolderOpen size={18} />
                    浏览
                  </button>
                </div>
              </div>
            </div>
            <p className="mt-3 text-xs text-gray-500">默认使用只读权限。</p>
            {createError && <p role="alert" className="mt-3 text-sm text-red-700">{createError}</p>}

            <div className="flex gap-3 mt-6">
              <button
                type="button"
                onClick={closeCreateDialog}
                disabled={createWorkspace.isPending}
                className="flex-1 px-4 py-2 border border-gray-300 rounded-lg hover:bg-gray-50"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={createWorkspace.isPending}
                className="flex-1 px-4 py-2 bg-[#171717] text-white rounded-lg hover:bg-black disabled:opacity-50"
              >
                {createWorkspace.isPending ? '正在创建…' : '创建'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Directory picker */}
      {showDirectoryPicker && (
        <DirectoryPicker
          initialPath={newWorkspacePath}
          onSelect={(path) => {
            setNewWorkspacePath(path);
            setShowDirectoryPicker(false);
          }}
          onCancel={() => setShowDirectoryPicker(false)}
        />
      )}
    </div>
  );
}
