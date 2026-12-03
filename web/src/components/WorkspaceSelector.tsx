import { Plus } from 'lucide-react';
import { useAppStore } from '../store';
import { useWorkspaces, useSessions } from '../hooks/useApi';
import WorkspaceCard from './WorkspaceCard';

export default function WorkspaceSelector() {
  const {
    currentWorkspace,
    setCurrentWorkspace,
    setCurrentSession,
    clearMessages,
  } = useAppStore();

  const { data: workspaces = [], isLoading: loadingWorkspaces } = useWorkspaces();

  const { data: sessions = [], isLoading: loadingSessions } = useSessions(
    currentWorkspace?.id || '',
    10
  );

  const handleWorkspaceSelect = (workspaceId: string) => {
    const workspace = workspaces.find((w) => w.id === workspaceId);
    if (workspace) {
      setCurrentWorkspace(workspace);
      setCurrentSession(null);
      clearMessages();
    }
  };

  const handleSessionChange = (sessionId: string) => {
    const session = sessions.find((s) => s.id === sessionId);
    setCurrentSession(session || null);
    clearMessages();
  };

  const handleNewSession = () => {
    setCurrentSession(null);
    clearMessages();
  };

  return (
    <div className="p-4 space-y-4">
      {/* Workspaces section */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <label className="block text-sm font-semibold text-gray-700">
            Workspaces
          </label>
          <button
            className="p-1.5 text-blue-600 hover:bg-blue-50 rounded-lg"
            title="Create workspace"
          >
            <Plus size={18} />
          </button>
        </div>

        {loadingWorkspaces ? (
          <div className="text-sm text-gray-500 text-center py-4">
            Loading workspaces...
          </div>
        ) : workspaces.length === 0 ? (
          <div className="text-sm text-gray-500 text-center py-4">
            No workspaces found
          </div>
        ) : (
          <div className="space-y-2">
            {workspaces.map((workspace) => (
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

      {/* Sessions section */}
      {currentWorkspace && (
        <div>
          <label className="block text-sm font-semibold mb-3 text-gray-700">
            Recent Sessions
          </label>

          {loadingSessions ? (
            <div className="text-sm text-gray-500 text-center py-4">
              Loading sessions...
            </div>
          ) : (
            <div className="space-y-1">
              <button
                onClick={handleNewSession}
                className="w-full px-3 py-2.5 text-left rounded-lg hover:bg-blue-50 flex items-center gap-2 border-2 border-dashed border-gray-300 text-gray-600 hover:border-blue-300 hover:text-blue-600"
              >
                <Plus size={16} />
                <span className="text-sm font-medium">New Session</span>
              </button>

              {sessions.map((session) => (
                <button
                  key={session.id}
                  onClick={() => handleSessionChange(session.id)}
                  className="w-full px-3 py-2.5 text-left rounded-lg hover:bg-gray-100 border border-gray-200"
                >
                  <div className="text-sm font-medium text-gray-900 truncate">
                    {session.title || 'Untitled Session'}
                  </div>
                  <div className="text-xs text-gray-500 mt-0.5">
                    {new Date(session.created_at).toLocaleDateString()}
                  </div>
                </button>
              ))}

              {sessions.length === 0 && (
                <div className="text-sm text-gray-500 text-center py-4">
                  No sessions yet
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
