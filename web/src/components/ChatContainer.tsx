import { useState, useRef, useEffect } from 'react';
import { Send } from 'lucide-react';
import { useAppStore } from '../store';
import { useCreateRun } from '../hooks/useApi';
import { useSSE } from '../hooks/useSSE';
import MessageList from './MessageList';
import RunStatus from './RunStatus';
import type { Message } from '../types';

export default function ChatContainer() {
  const [input, setInput] = useState('');
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const {
    currentWorkspace,
    currentSession,
    messages,
    addMessage,
    isLoading,
    setIsLoading,
    setError,
  } = useAppStore();

  const createRun = useCreateRun(currentWorkspace?.id || '');

  // SSE connection for streaming responses
  const sseUrl = currentRunId && currentWorkspace
    ? `/api/workspaces/${currentWorkspace.id}/runs/${currentRunId}/stream`
    : null;

  const { isConnected } = useSSE(sseUrl, {
    onMessage: (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === 'message') {
          const assistantMessage: Message = {
            id: data.id || Date.now().toString(),
            role: 'assistant',
            content: data.content,
            timestamp: new Date().toISOString(),
          };
          addMessage(assistantMessage);
        } else if (data.type === 'tool_call') {
          // Handle tool calls
          const toolMessage: Message = {
            id: Date.now().toString(),
            role: 'tool',
            content: `Calling tool: ${data.tool_name}`,
            timestamp: new Date().toISOString(),
            tool_calls: [data],
          };
          addMessage(toolMessage);
        } else if (data.type === 'run_complete') {
          setIsLoading(false);
          setCurrentRunId(null);
        } else if (data.type === 'error') {
          setError(data.message || 'An error occurred');
          setIsLoading(false);
          setCurrentRunId(null);
        }
      } catch (err) {
        console.error('Failed to parse SSE event:', err);
      }
    },
    onError: () => {
      setError('Connection to server lost');
      setIsLoading(false);
    },
  });

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (!input.trim() || !currentWorkspace) return;

    const userMessage: Message = {
      id: Date.now().toString(),
      role: 'user',
      content: input.trim(),
      timestamp: new Date().toISOString(),
    };

    addMessage(userMessage);
    setInput('');
    setIsLoading(true);
    setError(null);

    try {
      const run = await createRun.mutateAsync({
        user_message: userMessage.content,
        session_id: currentSession?.id,
      });

      setCurrentRunId(run.run_id);

    } catch (error) {
      setError(error instanceof Error ? error.message : 'Failed to send message');
      setIsLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
      {/* Status bar */}
      {isLoading && (
        <div className="border-b p-2 bg-gray-50">
          <RunStatus status="running" />
        </div>
      )}

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {!currentWorkspace ? (
          <div className="text-center text-gray-500 py-8">
            <p className="text-lg">Please select a workspace to start</p>
          </div>
        ) : (
          <>
            <MessageList messages={messages} />
            <div ref={messagesEndRef} />
          </>
        )}
      </div>

      {/* Input area */}
      <div className="border-t p-4">
        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              currentWorkspace
                ? 'Type your message...'
                : 'Select a workspace first'
            }
            disabled={isLoading || !currentWorkspace}
            className="flex-1 px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500 disabled:bg-gray-100"
          />
          <button
            type="submit"
            disabled={isLoading || !currentWorkspace || !input.trim()}
            className="px-6 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400 disabled:cursor-not-allowed flex items-center gap-2"
          >
            <Send size={18} />
            Send
          </button>
        </form>
        {isConnected && (
          <div className="text-xs text-green-600 mt-2 flex items-center gap-1">
            <span className="w-2 h-2 bg-green-600 rounded-full animate-pulse"></span>
            Connected
          </div>
        )}
      </div>
    </div>
  );
}
