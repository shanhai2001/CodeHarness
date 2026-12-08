import { describe, it, expect, vi, beforeEach } from 'vitest';
import { act, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import RequestRecovery from '../RequestRecovery';
import * as useApi from '../../hooks/useApi';

// Mock the useRun hook
vi.mock('../../hooks/useApi', () => ({
  useRun: vi.fn(),
}));

describe('RequestRecovery', () => {
  let queryClient: QueryClient;
  const mockOnRecovered = vi.fn();
  const mockOnFailed = vi.fn();
  const mockOnDismiss = vi.fn();

  beforeEach(() => {
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
      },
    });
    vi.clearAllMocks();
  });

  const renderComponent = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <RequestRecovery
          workspaceId="workspace-1"
          runId="run-1"
          userMessage="Test message"
          onRecovered={mockOnRecovered}
          onFailed={mockOnFailed}
          onDismiss={mockOnDismiss}
        />
      </QueryClientProvider>
    );
  };

  it('shows checking state initially', () => {
    vi.mocked(useApi.useRun).mockReturnValue({
      data: undefined,
      isError: false,
      error: null,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();
    expect(screen.getByText('正在检查请求状态…')).toBeInTheDocument();
  });

  it('calls onRecovered when run is completed', async () => {
    vi.mocked(useApi.useRun).mockReturnValue({
      data: {
        run_id: 'run-1',
        session_id: 'session-1',
        workspace_id: 'workspace-1',
        status: 'COMPLETED',
        user_message: 'Test message',
        assistant_message: 'Test response',
        total_tokens: 100,
        created_at: new Date().toISOString(),
      },
      isError: false,
      error: null,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();

    await waitFor(() => {
      expect(mockOnRecovered).toHaveBeenCalledWith('Test response', 'session-1');
    });
  });

  it('calls onFailed when run failed', async () => {
    vi.mocked(useApi.useRun).mockReturnValue({
      data: {
        run_id: 'run-1',
        session_id: 'session-1',
        workspace_id: 'workspace-1',
        status: 'FAILED',
        user_message: 'Test message',
        assistant_message: null,
        error: 'Model error',
        total_tokens: 0,
        created_at: new Date().toISOString(),
      },
      isError: false,
      error: null,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();

    await waitFor(() => {
      expect(mockOnFailed).toHaveBeenCalledWith('Model error');
    });
  });

  it('shows running state when run is in progress', () => {
    vi.mocked(useApi.useRun).mockReturnValue({
      data: {
        run_id: 'run-1',
        session_id: 'session-1',
        workspace_id: 'workspace-1',
        status: 'RUNNING',
        user_message: 'Test message',
        assistant_message: null,
        total_tokens: 0,
        created_at: new Date().toISOString(),
      },
      isError: false,
      error: null,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();
    expect(screen.getByText('请求仍在处理中')).toBeInTheDocument();
  });

  it('handles query error', () => {
    vi.mocked(useApi.useRun).mockReturnValue({
      data: undefined,
      isError: true,
      error: new Error('Network error'),
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();
    expect(screen.getByText('请求处理失败')).toBeInTheDocument();
  });

  it('auto-dismisses after countdown on success', async () => {
    vi.useFakeTimers();

    vi.mocked(useApi.useRun).mockReturnValue({
      data: {
        run_id: 'run-1',
        session_id: 'session-1',
        workspace_id: 'workspace-1',
        status: 'COMPLETED',
        user_message: 'Test message',
        assistant_message: 'Test response',
        total_tokens: 100,
        created_at: new Date().toISOString(),
      },
      isError: false,
      error: null,
      refetch: vi.fn(),
    } as unknown as ReturnType<typeof useApi.useRun>);

    renderComponent();

    expect(mockOnRecovered).toHaveBeenCalled();

    // Each tick schedules the next one, so flush React effects between seconds.
    for (let second = 0; second < 5; second += 1) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
    }

    expect(mockOnDismiss).toHaveBeenCalled();
    vi.useRealTimers();
  });
});
