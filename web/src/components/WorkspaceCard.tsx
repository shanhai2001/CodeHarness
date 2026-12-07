import { Archive, ArchiveRestore, ChevronRight, Folder, PenSquare, Pin, PinOff } from 'lucide-react';
import type { Workspace } from '../types';

interface WorkspaceCardProps {
  workspace: Workspace;
  onToggle: () => void;
  onPin?: () => void;
  onArchive?: () => void;
  onNewChat?: () => void;
  onRestore?: () => void;
  isSelected?: boolean;
  isExpanded?: boolean;
  isPinned?: boolean;
  isArchiving?: boolean;
  isArchived?: boolean;
  isRestoring?: boolean;
}

const actionClassName = 'rounded-md p-1.5 text-gray-500 hover:bg-[#dedede] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:opacity-40';
const actionVisibility = 'opacity-60 group-hover:opacity-100 group-focus-within:opacity-100';

export default function WorkspaceCard({
  workspace,
  onToggle,
  onPin,
  onArchive,
  onNewChat,
  onRestore,
  isSelected = false,
  isExpanded = false,
  isPinned = false,
  isArchiving = false,
  isArchived = false,
  isRestoring = false,
}: WorkspaceCardProps) {
  return (
    <div className={`group flex items-center rounded-lg text-sm hover:bg-[#ececec] ${isSelected ? 'bg-[#ececec]' : ''} ${isArchived ? 'text-[#666]' : ''}`}>
      <button
        type="button"
        onClick={onToggle}
        title={`${workspace.root_path}${isArchived ? '（已归档）' : ''}`}
        aria-expanded={isExpanded}
        aria-controls={isExpanded ? `workspace-sessions-${workspace.id}` : undefined}
        className="min-w-0 flex flex-1 items-center gap-3 px-2 py-2 text-left"
      >
        <ChevronRight
          size={15}
          className={`shrink-0 text-[#8f8f8f] transition-transform ${isExpanded ? 'rotate-90' : ''}`}
          aria-hidden="true"
        />
        <Folder size={17} className="shrink-0" />
        <span className="truncate">{workspace.name}</span>
      </button>
      <div className="flex shrink-0 items-center pr-1">
        {isArchived ? (
          onRestore && (
            <button
              type="button"
              onClick={onRestore}
              disabled={isRestoring}
              aria-label={`恢复工作空间 ${workspace.name}`}
              title="恢复工作空间"
              className={`${actionClassName} opacity-100`}
            >
              <ArchiveRestore size={15} />
            </button>
          )
        ) : (
          <>
            {onPin && (
              <button
                type="button"
                onClick={onPin}
                aria-label={isPinned ? `取消置顶 ${workspace.name}` : `置顶 ${workspace.name}`}
                aria-pressed={isPinned}
                title={isPinned ? '取消置顶' : '置顶'}
                className={`${actionClassName} ${isPinned ? 'opacity-100' : actionVisibility}`}
              >
                {isPinned ? <PinOff size={15} /> : <Pin size={15} />}
              </button>
            )}
            {onArchive && (
              <button
                type="button"
                onClick={onArchive}
                disabled={isArchiving}
                aria-label={`归档 ${workspace.name}`}
                title="归档"
                className={`${actionClassName} ${actionVisibility}`}
              >
                <Archive size={15} />
              </button>
            )}
            {onNewChat && (
              <button
                type="button"
                onClick={onNewChat}
                aria-label={`在 ${workspace.name} 新建对话`}
                title="新建对话"
                className={`${actionClassName} ${actionVisibility}`}
              >
                <PenSquare size={15} />
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
