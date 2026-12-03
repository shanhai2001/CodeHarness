import { FolderOpen, Shield } from 'lucide-react';
import type { Workspace } from '../types';

interface WorkspaceCardProps {
  workspace: Workspace;
  onSelect: () => void;
  isSelected?: boolean;
}

export default function WorkspaceCard({ workspace, onSelect, isSelected }: WorkspaceCardProps) {
  const getPermissionBadge = (mode: string) => {
    const configs = {
      'read-only': { label: 'Read Only', color: 'bg-gray-100 text-gray-700' },
      'workspace-write': { label: 'Write', color: 'bg-blue-100 text-blue-700' },
      'trusted': { label: 'Trusted', color: 'bg-green-100 text-green-700' },
    };
    return configs[mode as keyof typeof configs] || configs['read-only'];
  };

  const permissionBadge = getPermissionBadge(workspace.permission_mode);

  return (
    <button
      onClick={onSelect}
      className={`w-full text-left p-4 rounded-lg border-2 transition-all hover:shadow-md ${
        isSelected
          ? 'border-blue-500 bg-blue-50'
          : 'border-gray-200 hover:border-gray-300'
      }`}
    >
      <div className="flex items-start gap-3">
        <div className="mt-1">
          <FolderOpen size={24} className={isSelected ? 'text-blue-600' : 'text-gray-600'} />
        </div>
        <div className="flex-1 min-w-0">
          <h3 className="font-semibold text-gray-900 truncate">{workspace.name}</h3>
          <p className="text-sm text-gray-500 truncate mt-1">{workspace.root_path}</p>
          <div className="flex items-center gap-2 mt-2">
            <span className={`text-xs px-2 py-1 rounded-full ${permissionBadge.color}`}>
              <Shield size={12} className="inline mr-1" />
              {permissionBadge.label}
            </span>
            <span className="text-xs text-gray-400">
              {new Date(workspace.created_at).toLocaleDateString()}
            </span>
          </div>
        </div>
      </div>
    </button>
  );
}
