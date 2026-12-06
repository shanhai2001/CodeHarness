import { Search, X, MessageSquare, Folder } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useSearchSessions, useWorkspaces } from '../hooks/useApi';
import { useAppStore } from '../store';
import type { Session, Workspace } from '../types';

export default function SearchDialog({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [search, setSearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const query = search.trim().toLocaleLowerCase();
  const { data: workspaces = [], isError: workspacesError } = useWorkspaces();
  const results = useSearchSessions(debouncedSearch);
  const matchingWorkspaces = query ? workspaces.filter((item) => item.name.toLocaleLowerCase().includes(query)) : [];

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(query), 250);
    return () => window.clearTimeout(timer);
  }, [query]);

  const selectWorkspace = (workspace: Workspace) => {
    const state = useAppStore.getState();
    state.setCurrentWorkspace(workspace);
    state.setCurrentSession(null);
    state.clearMessages();
    if (state.isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) state.toggleSidebar();
    onClose();
  };

  const selectSession = (session: Session) => {
    const workspace = workspaces.find((item) => item.id === session.workspace_id);
    if (session.workspace_id && !workspace) return;
    const state = useAppStore.getState();
    state.setCurrentWorkspace(workspace || null);
    state.setCurrentSession(session);
    state.clearMessages();
    if (state.isSidebarOpen && window.matchMedia('(max-width: 639px)').matches) state.toggleSidebar();
    onClose();
  };

  return (
    <dialog ref={dialogRef} aria-labelledby="search-title" onClose={onClose}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
      className="m-auto w-[min(92vw,600px)] max-w-none overflow-hidden rounded-[24px] border border-[#e8e8e8] bg-[#fff] p-0 text-[#171717] shadow-[0_24px_80px_rgba(0,0,0,0.2)] backdrop:bg-black/40">
      <div className="flex items-center gap-3 border-b border-[#f1f1ef] px-5 py-3.5">
        <Search size={19} className="shrink-0 text-[#777]" aria-hidden="true" />
        <label id="search-title" htmlFor="search-dialog-input" className="sr-only">搜索工作空间和会话</label>
        <input id="search-dialog-input" autoFocus value={search} maxLength={200} onChange={(event) => setSearch(event.target.value)}
          placeholder="搜索工作空间和会话" className="h-10 min-w-0 flex-1 rounded-lg bg-transparent px-1 text-[15px] outline-none placeholder:text-[#a0a0a0] focus-visible:ring-2 focus-visible:ring-[#aaa]" />
        <button type="button" onClick={onClose} aria-label="关闭搜索" className="rounded-lg p-2 text-[#777] hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555]"><X size={18} /></button>
      </div>
      <div className="max-h-[min(60vh,480px)] min-h-24 overflow-y-auto p-2" aria-live="polite">
        {!query ? <p className="px-4 py-5 text-sm text-[#888]">搜索工作空间名称、会话标题和已保存的对话。</p> : <>
          {workspacesError && <p role="alert" className="px-3 py-2 text-sm text-red-700">无法加载工作空间。</p>}
          {matchingWorkspaces.length > 0 && <section><h2 className="px-3 py-2 text-xs font-medium text-[#888]">工作空间</h2>
            {matchingWorkspaces.map((workspace) => <button key={workspace.id} type="button" onClick={() => selectWorkspace(workspace)} className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left text-sm hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555]"><Folder size={17} className="shrink-0 text-[#888]" aria-hidden="true" /><span className="truncate">{workspace.name}</span></button>)}
          </section>}
          <section><h2 className="px-3 py-2 text-xs font-medium text-[#888]">会话</h2>
            {query !== debouncedSearch || results.isLoading ? <p className="px-3 py-3 text-sm text-[#888]">正在搜索…</p> : results.isError ? <p role="alert" className="px-3 py-3 text-sm text-red-700">搜索失败，请重试。</p> : results.data?.length ? results.data.map((session) => <button key={session.id} type="button" onClick={() => selectSession(session)} className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left hover:bg-[#f1f1f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#555]"><MessageSquare size={17} className="shrink-0 text-[#888]" aria-hidden="true" /><span className="min-w-0"><span className="block truncate text-sm">{session.title || '未命名会话'}</span>{session.workspace_id && <span className="block truncate text-xs text-[#888]">{workspaces.find((item) => item.id === session.workspace_id)?.name}</span>}</span></button>) : <p className="px-3 py-3 text-sm text-[#888]">未找到匹配的会话</p>}
          </section>
        </>}
      </div>
    </dialog>
  );
}
