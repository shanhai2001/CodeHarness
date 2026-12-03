import type { Message } from '../types';

interface MessageListProps {
  messages: Message[];
}

export default function MessageList({ messages }: MessageListProps) {
  if (messages.length === 0) {
    return (
      <div className="text-center text-gray-500 py-8">
        <p className="text-lg">👋 Welcome to CodeHarness!</p>
        <p className="text-sm mt-2">Start a conversation by typing a message below.</p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {messages.map((message) => (
        <div
          key={message.id}
          className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
        >
          <div
            className={`max-w-[80%] px-4 py-3 rounded-lg ${
              message.role === 'user'
                ? 'bg-blue-600 text-white'
                : 'bg-gray-100 text-gray-900'
            }`}
          >
            <div className="flex items-start gap-2">
              <div className="font-semibold text-sm">
                {message.role === 'user' ? 'You' : 'Assistant'}
              </div>
            </div>
            <div className="mt-1 whitespace-pre-wrap break-words">
              {message.content}
            </div>
            {message.tool_calls && message.tool_calls.length > 0 && (
              <div className="mt-2 text-sm opacity-75">
                <div className="font-semibold">Tool Calls:</div>
                {message.tool_calls.map((call) => (
                  <div key={call.id} className="ml-2 mt-1">
                    🔧 {call.name}
                  </div>
                ))}
              </div>
            )}
            <div className="text-xs opacity-75 mt-2">
              {new Date(message.timestamp).toLocaleTimeString()}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
