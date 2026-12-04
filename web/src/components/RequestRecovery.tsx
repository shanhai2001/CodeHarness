import { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle, XCircle, RefreshCw } from 'lucide-react';
import { useRun } from '../hooks/useApi';

interface RequestRecoveryProps {
  workspaceId: string;
  runId: string;
  userMessage: string;
  onRecovered: (assistantMessage: string, sessionId: string) => void;
  onFailed: (error: string) => void;
  onDismiss: () => void;
}

export default function RequestRecovery({
  workspaceId,
  runId,
  userMessage,
  onRecovered,
  onFailed,
  onDismiss,
}: RequestRecoveryProps) {
  const { data: run, isError, error, refetch } = useRun(workspaceId, runId);
  const [checking, setChecking] = useState(true);
  const [countdown, setCountdown] = useState(5);

  useEffect(() => {
    if (run) {
      setChecking(false);

      if (run.status === 'COMPLETED' && run.assistant_message) {
        // Successfully recovered
        onRecovered(run.assistant_message, run.session_id);
      } else if (run.status === 'FAILED') {
        // Run failed
        onFailed(run.error || '处理失败');
      }
      // If still RUNNING, keep polling (useRun handles this)
    }
  }, [run, onRecovered, onFailed]);

  useEffect(() => {
    if (isError) {
      setChecking(false);
    }
  }, [isError]);

  // Auto-dismiss countdown when successfully recovered
  useEffect(() => {
    if (run?.status === 'COMPLETED' && countdown > 0) {
      const timer = setTimeout(() => setCountdown(countdown - 1), 1000);
      return () => clearTimeout(timer);
    }
    if (countdown === 0) {
      onDismiss();
    }
  }, [run?.status, countdown, onDismiss]);

  const handleRetryCheck = () => {
    setChecking(true);
    refetch();
  };

  return (
    <div className="border-b bg-blue-50 p-4">
      <div className="max-w-[768px] mx-auto">
        {checking ? (
          <div className="flex items-start gap-3">
            <RefreshCw size={20} className="text-blue-600 mt-0.5 animate-spin" />
            <div className="flex-1">
              <p className="text-sm font-medium text-blue-900">正在检查请求状态…</p>
              <p className="text-xs text-blue-700 mt-1">
                消息：{userMessage.slice(0, 50)}{userMessage.length > 50 ? '...' : ''}
              </p>
            </div>
          </div>
        ) : run?.status === 'COMPLETED' ? (
          <div className="flex items-start gap-3">
            <CheckCircle size={20} className="text-green-600 mt-0.5" />
            <div className="flex-1">
              <p className="text-sm font-medium text-green-900">请求已成功完成</p>
              <p className="text-xs text-green-700 mt-1">
                回复已恢复 · {countdown > 0 ? `${countdown}秒后自动关闭` : '正在关闭…'}
              </p>
            </div>
            <button
              onClick={onDismiss}
              className="text-xs text-green-700 hover:text-green-900 underline"
            >
              立即关闭
            </button>
          </div>
        ) : run?.status === 'RUNNING' ? (
          <div className="flex items-start gap-3">
            <RefreshCw size={20} className="text-blue-600 mt-0.5 animate-spin" />
            <div className="flex-1">
              <p className="text-sm font-medium text-blue-900">请求仍在处理中</p>
              <p className="text-xs text-blue-700 mt-1">请稍候，正在等待响应…</p>
            </div>
          </div>
        ) : run?.status === 'FAILED' || isError ? (
          <div className="flex items-start gap-3">
            <XCircle size={20} className="text-red-600 mt-0.5" />
            <div className="flex-1">
              <p className="text-sm font-medium text-red-900">请求处理失败</p>
              <p className="text-xs text-red-700 mt-1">
                {run?.error || (error instanceof Error ? error.message : '无法查询请求状态')}
              </p>
            </div>
            <button
              onClick={onDismiss}
              className="text-xs text-red-700 hover:text-red-900 underline"
            >
              关闭
            </button>
          </div>
        ) : (
          <div className="flex items-start gap-3">
            <AlertCircle size={20} className="text-orange-600 mt-0.5" />
            <div className="flex-1">
              <p className="text-sm font-medium text-orange-900">无法确定请求状态</p>
              <p className="text-xs text-orange-700 mt-1">
                网络连接中断，无法查询请求是否已处理
              </p>
            </div>
            <div className="flex gap-2">
              <button
                onClick={handleRetryCheck}
                className="text-xs text-orange-700 hover:text-orange-900 underline"
              >
                重试查询
              </button>
              <button
                onClick={onDismiss}
                className="text-xs text-orange-700 hover:text-orange-900 underline"
              >
                关闭
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
