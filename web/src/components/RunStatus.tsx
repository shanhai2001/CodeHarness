import { Clock, Zap, Activity } from 'lucide-react';

interface RunStatusProps {
  status: 'queued' | 'running' | 'completed' | 'failed';
  usage?: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
  elapsed?: number; // seconds
}

export default function RunStatus({ status, usage, elapsed }: RunStatusProps) {
  const getStatusColor = () => {
    switch (status) {
      case 'queued':
        return 'text-gray-600 bg-gray-100';
      case 'running':
        return 'text-blue-600 bg-blue-100';
      case 'completed':
        return 'text-green-600 bg-green-100';
      case 'failed':
        return 'text-red-600 bg-red-100';
    }
  };

  const getStatusText = () => {
    switch (status) {
      case 'queued':
        return 'Queued';
      case 'running':
        return 'Running';
      case 'completed':
        return 'Completed';
      case 'failed':
        return 'Failed';
    }
  };

  const formatElapsed = (seconds?: number) => {
    if (!seconds) return '--';
    if (seconds < 60) return `${seconds}s`;
    const minutes = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${minutes}m ${secs}s`;
  };

  return (
    <div className="flex items-center gap-4 text-sm">
      {/* Status badge */}
      <div className={`px-3 py-1 rounded-full font-medium ${getStatusColor()}`}>
        {getStatusText()}
      </div>

      {/* Token usage */}
      {usage && (
        <div className="flex items-center gap-1 text-gray-600">
          <Zap size={14} />
          <span>{usage.total_tokens.toLocaleString()} tokens</span>
        </div>
      )}

      {/* Elapsed time */}
      {elapsed !== undefined && (
        <div className="flex items-center gap-1 text-gray-600">
          <Clock size={14} />
          <span>{formatElapsed(elapsed)}</span>
        </div>
      )}

      {/* Activity indicator for running */}
      {status === 'running' && (
        <div className="flex items-center gap-1 text-blue-600">
          <Activity size={14} className="animate-pulse" />
          <span>Processing</span>
        </div>
      )}
    </div>
  );
}
