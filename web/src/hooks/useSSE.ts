import { useEffect, useRef, useState } from 'react';

interface UseSSEOptions {
  onMessage?: (event: MessageEvent) => void;
  onError?: (error: Event) => void;
  onOpen?: () => void;
  reconnect?: boolean;
  reconnectInterval?: number;
}

export function useSSE(url: string | null, options: UseSSEOptions = {}) {
  const {
    onMessage,
    onError,
    onOpen,
    reconnect = true,
    reconnectInterval = 3000,
  } = options;

  const [isConnected, setIsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Store latest callbacks to avoid reconnecting when callbacks change
  const onMessageRef = useRef(onMessage);
  const onErrorRef = useRef(onError);
  const onOpenRef = useRef(onOpen);

  // Track whether this connection should remain active
  const isActiveRef = useRef(false);

  // Session ID to prevent stale connection events from affecting new sessions
  const sessionIdRef = useRef(0);

  // Update callback refs on every render (doesn't trigger effect)
  useEffect(() => {
    onMessageRef.current = onMessage;
    onErrorRef.current = onError;
    onOpenRef.current = onOpen;
  });

  useEffect(() => {
    if (!url) {
      // URL is null, ensure clean state
      isActiveRef.current = false;
      setIsConnected(false);
      return;
    }

    // Mark this session as active
    isActiveRef.current = true;
    const currentSessionId = ++sessionIdRef.current;

    const connect = () => {
      // Don't connect if session is no longer active
      if (!isActiveRef.current || currentSessionId !== sessionIdRef.current) {
        return;
      }

      // Clear any existing reconnect timer to prevent duplicates
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = null;
      }

      // Close existing connection before creating new one
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }

      try {
        const eventSource = new EventSource(url);
        eventSourceRef.current = eventSource;

        eventSource.onopen = () => {
          // Ignore if this instance is stale (not the current one) or session changed
          if (eventSource !== eventSourceRef.current || currentSessionId !== sessionIdRef.current) {
            eventSource.close();
            return;
          }

          setIsConnected(true);
          setError(null);
          onOpenRef.current?.();
        };

        eventSource.onmessage = (event) => {
          // Ignore if this instance is stale (not the current one) or session changed
          if (eventSource !== eventSourceRef.current || currentSessionId !== sessionIdRef.current) {
            return;
          }
          onMessageRef.current?.(event);
        };

        eventSource.onerror = (error) => {
          // Ignore if this instance is stale (not the current one) or session changed
          if (eventSource !== eventSourceRef.current || currentSessionId !== sessionIdRef.current) {
            return;
          }

          setIsConnected(false);
          setError('Connection error');
          onErrorRef.current?.(error);

          // Close this connection and clear ref
          eventSource.close();
          if (eventSourceRef.current === eventSource) {
            eventSourceRef.current = null;
          }

          // Only reconnect if still active, no pending timer, and session unchanged
          if (
            reconnect &&
            isActiveRef.current &&
            currentSessionId === sessionIdRef.current &&
            !reconnectTimeoutRef.current
          ) {
            reconnectTimeoutRef.current = setTimeout(() => {
              reconnectTimeoutRef.current = null;
              connect();
            }, reconnectInterval);
          }
        };
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to connect');
        setIsConnected(false);
      }
    };

    connect();

    // Cleanup
    return () => {
      // Mark connection as inactive to prevent reconnection
      isActiveRef.current = false;
      setIsConnected(false);

      // Clear reconnect timer
      if (reconnectTimeoutRef.current) {
        clearTimeout(reconnectTimeoutRef.current);
        reconnectTimeoutRef.current = null;
      }

      // Close connection
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
    };
  }, [url, reconnect, reconnectInterval]); // Only depend on URL and reconnect config

  const close = () => {
    // Mark connection as inactive to prevent reconnection
    isActiveRef.current = false;
    setIsConnected(false);

    // Clear reconnect timer
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }

    // Close connection
    if (eventSourceRef.current) {
      eventSourceRef.current.close();
      eventSourceRef.current = null;
    }
  };

  return { isConnected, error, close };
}
