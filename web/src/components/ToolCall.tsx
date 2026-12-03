import { useState } from 'react';
import { AlertCircle, CheckCircle, Loader2, XCircle } from 'lucide-react';
import type { ToolCall as ToolCallType } from '../types';

interface ToolCallProps {
  toolCall: ToolCallType;
  result?: {
    status: 'success' | 'error';
    content: string;
    error?: string;
  };
  status: 'running' | 'completed' | 'failed';
}

export default function ToolCall({ toolCall, result, status }: ToolCallProps) {
  const [isExpanded, setIsExpanded] = useState(false);

  const getStatusIcon = () => {
    switch (status) {
      case 'running':
        return <Loader2 size={16} className="animate-spin text-blue-500" />;
      case 'completed':
        return <CheckCircle size={16} className="text-green-500" />;
      case 'failed':
        return <XCircle size={16} className="text-red-500" />;
    }
  };

  const getStatusColor = () => {
    switch (status) {
      case 'running':
        return 'border-blue-200 bg-blue-50';
      case 'completed':
        return 'border-green-200 bg-green-50';
      case 'failed':
        return 'border-red-200 bg-red-50';
    }
  };

  return (
    <div className={`border rounded-lg p-3 ${getStatusColor()}`}>
      <div
        className="flex items-center justify-between cursor-pointer"
        onClick={() => setIsExpanded(!isExpanded)}
      >
        <div className="flex items-center gap-2">
          {getStatusIcon()}
          <span className="font-mono text-sm font-semibold">{toolCall.name}</span>
        </div>
        <span className="text-xs text-gray-500">
          {status === 'running' ? 'Running...' : status}
        </span>
      </div>

      {isExpanded && (
        <div className="mt-3 space-y-2">
          {/* Arguments */}
          <div>
            <div className="text-xs font-semibold text-gray-600 mb-1">Arguments:</div>
            <pre className="text-xs bg-white p-2 rounded border overflow-x-auto">
              {JSON.stringify(toolCall.arguments, null, 2)}
            </pre>
          </div>

          {/* Result */}
          {result && (
            <div>
              <div className="text-xs font-semibold text-gray-600 mb-1">
                {result.status === 'error' ? 'Error:' : 'Result:'}
              </div>
              <div className="text-xs bg-white p-2 rounded border">
                {result.error ? (
                  <div className="text-red-600 flex items-start gap-2">
                    <AlertCircle size={14} className="mt-0.5 flex-shrink-0" />
                    <span>{result.error}</span>
                  </div>
                ) : (
                  <div className="whitespace-pre-wrap">{result.content}</div>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
