import { Plus, PenSquare, Pin, PinOff, Pencil, Check, Archive, ArchiveRestore, FolderOpen } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useAppStore } from '../store';
import { useWorkspaces, useRecentSessions, useCreateWorkspace, useSearchSessions, useRenameSession, useArchivedSessions, useSetSessionArchive } from '../hooks/useApi';
import WorkspaceCard from './WorkspaceCard';
import DirectoryPicker from './DirectoryPicker';

export default function WorkspaceSelector({ searchOpen }: { searchOpen: boolean }) {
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
  const createWorkspace = useCreateWorkspace();
  const [showCreateDialog, setShowCreateDialog] = useState(false);
  const [showDirectoryPicker, setShowDirectoryPicker] = useState(false);
  const [newWorkspaceName, setNewWorkspaceName] = useState('');
  const [newWorkspacePath, setNewWorkspacePath] = useState('');
  const [createError, setCreateError] = useState('');
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [pinError, setPinError] = useState('');
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameTitle, setRenameTitle] = useState('');
  const [renameError, setRenameError] = useState('');
  const [archiveError, setArchiveError] = useState('');
  const [showArchived, setShowArchived] = useState(false);
  const renameSession = useRenameSession();
  const archiveSession = useSetSessionArchive();
  const archivedSessions = useArchivedSessions(showArchived);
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

  useEffect(() => {
    const timeout = window.setTimeout(() => setDebouncedSearch(search.trim().toLocaleLowerCase()), 250);
    return () => window.clearTimeout(timeout);
  }, [search]);

  const { data: sessions = [], isLoading: loadingSessions, isError: sessionsError } = useRecentSessions();
  const query = searchOpen ? search.trim().toLocaleLowerCase() : '';
  const searchResults = useSearchSessions(searchOpen ? debouncedSearch : '');
  const visibleWorkspaces = workspaces.filter((workspace) => workspace.name.toLocaleLowerCase().includes(query));
  const visibleSessions = sessions.filter((session) => (session.title || '').toLocaleLowerCase().includes(query));
  const pinned = visibleSessions.filter((session) => pinnedSessions.includes(session.id));
  const recent = visibleSessions.filter((session) => !pinnedSessions.includes(session.id));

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

  const renderSession = (session: (typeof sessions)[number]) => {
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
        <button onClick={() => handleSessionChange(session.id)} className="min-w-0 flex-1 px-2 py-2 text-left text-sm truncate">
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

  const handleWorkspaceSelect = (workspaceId: string) => {
    const workspace = workspaces.find((w) => w.id === workspaceId);
    if (workspace) {
      setCurrentWorkspace(workspace);
      setCurrentSession(null);
      clearMessages();
      if (isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) {
        toggleSidebar();
      }
    }
  };

  const handleSessionChange = (sessionId: string) => {
    const session = sessions.find((s) => s.id === sessionId);
    const workspace = workspaces.find((item) => item.id === session?.workspace_id);
    if (!session || (session.workspace_id && !workspace)) return;
    setCurrentWorkspace(workspace || null);
    setCurrentSession(session);
    clearMessages();
    if (isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) toggleSidebar();
  };

  const handleNewSession = () => {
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
      {searchOpen && (
        <div className="px-2 pt-2">
          <input autoFocus aria-label="搜索工作空间和会话" value={search} maxLength={200} onChange={(event) => setSearch(event.target.value)} placeholder="搜索工作空间和会话" className="w-full rounded-lg border border-[#ddd] bg-white px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-gray-400" />
          {query && <div className="mt-3 space-y-1">
            <div className="text-xs text-gray-500">搜索标题和已保存的对话，最多显示 50 条</div>
            {query !== debouncedSearch || searchResults.isLoading ? <p className="text-sm text-gray-500">正在搜索…</p> : searchResults.isError ? <p role="alert" className="text-sm text-red-700">搜索失败，请重试。</p> : searchResults.data?.length ? searchResults.data.map((session) => (
              <button key={session.id} onClick={() => {
                const workspace = workspaces.find((item) => item.id === session.workspace_id);
                if (session.workspace_id && !workspace) return;
                setCurrentWorkspace(workspace || null);
                setCurrentSession(session);
                clearMessages();
                if (isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) toggleSidebar();
              }} className="block w-full rounded-lg px-2 py-2 text-left hover:bg-[#ececec]">
                <span className="block truncate text-sm">{session.title || '未命名会话'}</span>
                <span className="block truncate text-xs text-gray-500">{workspaces.find((item) => item.id === session.workspace_id)?.name}</span>
              </button>
            )) : <p className="text-sm text-gray-500">未找到匹配的会话</p>}
          </div>}
        </div>
      )}

      <button onClick={handleNewSession} className="w-full flex items-center gap-3 px-2 py-2 text-sm rounded-lg hover:bg-[#ececec]">
        <PenSquare size={17} /> 新聊天
      </button>

      {pinError && <div role="alert" className="px-2 text-xs text-red-700">{pinError}</div>}
      {renameError && <div role="alert" className="px-2 text-xs text-red-700">{renameError}</div>}
      {archiveError && <div role="alert" className="px-2 text-xs text-red-700">{archiveError}</div>}

      {!searchOpen && pinned.length > 0 && (
        <div>
          <div className="text-xs font-medium mb-2 px-2 text-[#8f8f8f]">置顶</div>
          {loadingSessions ? (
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

      {/* Workspaces section */}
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
            {query ? '没有匹配的工作空间' : '暂无工作空间'}
          </div>
        ) : (
          <div className="space-y-0.5">
            {visibleWorkspaces.map((workspace) => (
              <WorkspaceCard
                key={workspace.id}
                workspace={workspace}
                onSelect={() => handleWorkspaceSelect(workspace.id)}
                isSelected={currentWorkspace?.id === workspace.id}
              />
            ))}
          </div>
        )}
      </div>

      {/* Recent sessions section */}
      <div>
        <div className="text-xs font-medium mb-2 px-2 text-[#8f8f8f]">最近</div>
        {loadingSessions ? (
          <div className="text-sm text-gray-500 text-center py-4">
            正在加载会话…
          </div>
        ) : sessionsError ? (
          <div role="alert" className="text-sm text-red-700 px-2 py-4">无法加载会话。</div>
        ) : (
          <div className="space-y-1">
            {recent.map(renderSession)}
            {visibleSessions.length === 0 && (
              <div className="text-sm text-gray-500 text-center py-4">
                {query ? '没有匹配的会话' : '暂无会话'}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Archived sessions section */}
      <div>
        <button type="button" onClick={() => setShowArchived((open) => !open)} aria-expanded={showArchived} className="w-full px-2 py-2 rounded-lg text-left text-sm text-gray-500 hover:bg-[#ececec]">{showArchived ? '收起已归档会话' : '查看已归档会话'}</button>
        {showArchived && <div className="mt-2 space-y-1">
          {archivedSessions.isLoading ? <p className="px-2 text-sm text-gray-500">正在加载…</p> : archivedSessions.isError ? <p role="alert" className="px-2 text-sm text-red-700">无法加载已归档会话。</p> : archivedSessions.data?.length ? archivedSessions.data.map((session) => <div key={session.id} className="flex items-center gap-2 px-2 py-2 text-sm">
            <span className="min-w-0 flex-1 truncate">{session.title || '未命名会话'}</span>
            <button type="button" disabled={archiveSession.isPending} onClick={() => void updateArchive(session.workspace_id || '-', session.id, false)} aria-label="恢复会话" title="恢复会话" className="p-1.5 rounded-md hover:bg-gray-200"><ArchiveRestore size={15} /></button>
          </div>) : <p className="px-2 text-sm text-gray-500">暂无已归档会话</p>}
        </div>}
      </div>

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
