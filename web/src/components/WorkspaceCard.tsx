import { Folder } from 'lucide-react';
import type { Workspace } from '../types';

interface WorkspaceCardProps {
  workspace: Workspace;
  onSelect: () => void;
  isSelected?: boolean;
}

export default function WorkspaceCard({ workspace, onSelect, isSelected }: WorkspaceCardProps) {
  return (
    <button
      onClick={onSelect}
      title={workspace.root_path}
      className={`w-full flex items-center gap-3 text-left px-2 py-2 rounded-lg text-sm hover:bg-[#ececec] ${isSelected ? 'bg-[#ececec]' : ''}`}
    >
      <Folder size={17} className="shrink-0" />
      <span className="truncate">{workspace.name}</span>
    </button>
  );
}
