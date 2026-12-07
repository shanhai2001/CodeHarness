import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useAppStore } from '../store';
import { ApiError, answerAgentQuestion, cancelAgentRun, getActiveAgentRun, getAgentRun, getSessionMessages, getWorkspace, recoverAgentRun, startAgentRun } from '../services/api';
import type { AgentMode, AgentQuestion, ProcessStep, ReasoningEffort } from '../types';

type Tracked = { workspaceId: string; sessionId: string; runId: string };
type Pending = { workspaceId: string; runId: string };
const PENDING_KEY = 'codeharness.pending-agent-run';

function pendingRuns(): Pending[] {
  try {
    const value = JSON.parse(localStorage.getItem(PENDING_KEY) || '[]') as Pending | Pending[];
    return (Array.isArray(value) ? value : value?.runId ? [value] : [])
      .filter((item) => typeof item.runId === 'string' && typeof item.workspaceId === 'string');
  } catch { return []; }
}

function remember(value: Pending) {
  try {
    localStorage.setItem(PENDING_KEY, JSON.stringify([...pendingRuns().filter((item) => item.runId !== value.runId), value]));
  } catch { /* The run remains available through session history. */ }
}

function forget(runId: string) {
  try {
    const remaining = pendingRuns().filter((item) => item.runId !== runId);
    if (remaining.length) localStorage.setItem(PENDING_KEY, JSON.stringify(remaining));
    else localStorage.removeItem(PENDING_KEY);
  } catch { /* Ignore inaccessible local storage. */ }
}

function current(workspaceId: string, sessionId: string | null) {
  const state = useAppStore.getState();
  return (state.currentWorkspace?.id || '-') === workspaceId && (state.currentSession?.id || null) === sessionId;
}

export function useAgentConversation(workspaceId: string, sessionId: string | null) {
  const queryClient = useQueryClient();
  const setIsLoading = useAppStore((s) => s.setIsLoading);
  const setError = useAppStore((s) => s.setError);
  const [tracked, setTracked] = useState<Tracked | null>(null);
  const [question, setQuestion] = useState<AgentQuestion | null>(null);
  const [streamText, setStreamText] = useState('');
  const [processSteps, setProcessSteps] = useState<ProcessStep[]>([]);
  const [unknown, setUnknown] = useState(false);
  const [runMode, setRunMode] = useState<AgentMode | null>(null);
  const [runModel, setRunModel] = useState<string | null>(null);
  const [runEffort, setRunEffort] = useState<ReasoningEffort | null>(null);
  const [answerError, setAnswerError] = useState<string | null>(null);
  const [answerPending, setAnswerPending] = useState(false);
  const [epoch, setEpoch] = useState(0);
  const cursor = useRef(0);
  const streamTextRef = useRef('');
  const starting = useRef(false);
  const answering = useRef(false);

  const resetStream = useCallback(() => {
    streamTextRef.current = '';
    setStreamText('');
  }, []);

  const commitStreamToProcess = useCallback((id: string) => {
    const content = streamTextRef.current;
    if (!content.trim()) {
      resetStream();
      return;
    }
    streamTextRef.current = '';
    setStreamText('');
    setProcessSteps((steps) => (
      steps.some((step) => step.id === id)
        ? steps
        : [...steps, { id, kind: 'model', content, tool: null, status: 'completed' }]
    ));
  }, [resetStream]);

  // Restore a run whose start response may have been lost, without re-sending it.
  useEffect(() => {
    let alive = true;
    const restore = async () => {
      const records = pendingRuns();
      const pending = records[records.length - 1];
      if (!pending?.workspaceId || !pending.runId || !current('-', null)) return;
      try {
        const run = await getAgentRun(pending.workspaceId, pending.runId);
        const workspace = pending.workspaceId === '-' ? null : await getWorkspace(pending.workspaceId);
        if (!alive || !current('-', null)) return;
        useAppStore.getState().setCurrentWorkspace(workspace);
        useAppStore.getState().setCurrentSession({ id: run.session_id, workspace_id: run.workspace_id, created_at: run.created_at });
      } catch {
        if (alive) setError('上次请求的状态未知。请检查对应会话，避免重复发送。');
      }
    };
    void restore();
    return () => { alive = false; };
  }, [setError]);

  // Re-discover the active run when a user selects or returns to a session.
  useEffect(() => {
    let alive = true;
    setTracked(null);
    setQuestion(null);
    setAnswerError(null);
    resetStream();
    setProcessSteps([]);
    setUnknown(false);
    setRunMode(null);
    setRunModel(null);
    setRunEffort(null);
    cursor.current = 0;
    if (!sessionId) {
      if (!starting.current) setIsLoading(false);
      return () => { alive = false; };
    }
    setIsLoading(true);
    void getActiveAgentRun(workspaceId, sessionId).then(({ run_id }) => {
      if (!alive) return;
      if (run_id) setTracked({ workspaceId, sessionId, runId: run_id });
      else setIsLoading(false);
    }).catch(() => {
      if (!alive) return;
      setUnknown(true);
      setError('无法确认此会话是否有正在运行的任务，请检查连接后重试。');
    });
    return () => { alive = false; };
  }, [workspaceId, sessionId, setIsLoading, setError, resetStream]);

  useEffect(() => {
    if (!tracked || !current(tracked.workspaceId, tracked.sessionId)) return;
    let alive = true;
    let source: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;

    const refresh = async () => {
      try {
        const run = await getAgentRun(tracked.workspaceId, tracked.runId);
        if (!alive || !current(tracked.workspaceId, tracked.sessionId)) return;
        setRunMode(run.permission_mode);
        setRunModel(run.model_config_id || run.model_id);
        setRunEffort(run.reasoning_effort);
        if (run.status === 'WAITING_USER') {
          source?.close();
          setQuestion(run.question);
          setIsLoading(true);
          setUnknown(false);
          return;
        }
        if (run.status === 'COMPLETED' || run.status === 'FAILED' || run.status === 'CANCELLED') {
          source?.close();
          const messages = await getSessionMessages(tracked.workspaceId, tracked.sessionId);
          if (!alive || !current(tracked.workspaceId, tracked.sessionId)) return;
          useAppStore.getState().setMessages(messages);
          resetStream();
          setProcessSteps([]);
          setQuestion(null);
          setIsLoading(false);
          setUnknown(false);
          setTracked(null);
          if (run.status === 'FAILED') setError(run.error || '运行失败，请检查状态后再操作。');
          forget(tracked.runId);
          void queryClient.invalidateQueries({ queryKey: ['sessions', tracked.workspaceId] });
          void queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
          void queryClient.invalidateQueries({ queryKey: ['messages', tracked.workspaceId, tracked.sessionId] });
          return;
        }
        if (run.execution_state === 'unknown') {
          source?.close();
          setUnknown(true);
          setError('运行状态未知，服务可能已重启。请检查记录，避免重复执行。');
          return;
        }
        setUnknown(false);
        setIsLoading(true);
        connect();
      } catch {
        if (!alive) return;
        source?.close();
        setUnknown(true);
        setError('无法确认运行状态，请检查连接后重试。');
      }
    };

    const connect = () => {
      if (!alive || source) return;
      source = new EventSource(`/api/workspaces/${tracked.workspaceId}/agent-runs/${tracked.runId}/events?after=${cursor.current}`);
      source.onmessage = (event) => {
        if (!alive || !current(tracked.workspaceId, tracked.sessionId)) return;
        try {
          const item = JSON.parse(event.data) as {
            sequence?: number;
            type: string;
            data: { text?: string; tool?: string; tool_calls?: number };
          };
          if (item.sequence && item.sequence <= cursor.current) return;
          if (item.sequence) cursor.current = item.sequence;
          if (item.type === 'model.started') {
            commitStreamToProcess(`model-${item.sequence || Date.now()}`);
            setProcessSteps((steps) => steps.map((step) => (
              step.kind === 'tool' && step.status === 'running'
                ? { ...step, status: 'completed' }
                : step
            )));
          }
          if (item.type === 'model.stream.chunk') {
            streamTextRef.current += item.data.text || '';
            setStreamText(streamTextRef.current);
          }
          if (item.type === 'model.completed' && (item.data.tool_calls || 0) > 0) {
            commitStreamToProcess(`model-${item.sequence || Date.now()}`);
          }
          if (item.type === 'tool.started') {
            commitStreamToProcess(`model-${item.sequence || Date.now()}`);
            setProcessSteps((steps) => {
              if (steps.some((step) => step.id === `tool-${item.sequence}`)) return steps;
              const running = [...steps].reverse().find(
                (step) => step.kind === 'tool' && step.status === 'running',
              );
              if (running?.tool === (item.data.tool || '工具')) return steps;
              return [...steps, {
                id: `tool-${item.sequence}`,
                kind: 'tool',
                content: null,
                tool: item.data.tool || '工具',
                status: 'running',
              }];
            });
          }
          if (item.type === 'tool.completed' || item.type === 'tool.failed') {
            const status = item.type === 'tool.completed' ? 'completed' : 'failed';
            setProcessSteps((steps) => {
              const reverseIndex = [...steps].reverse().findIndex(
                (step) => step.kind === 'tool' && step.status === 'running',
              );
              if (reverseIndex === -1) return steps;
              const index = steps.length - 1 - reverseIndex;
              return steps.map((step, stepIndex) => (
                stepIndex === index ? { ...step, status } : step
              ));
            });
          }
          if (item.type === 'run.status' || item.type === 'snapshot') {
            source?.close(); source = null;
            void refresh();
          }
        } catch { setError('无法读取运行事件，请检查运行状态。'); }
      };
      source.onerror = () => {
        source?.close(); source = null;
        if (alive) retry = setTimeout(() => { void refresh(); }, 1000);
      };
    };
    void refresh();
    return () => { alive = false; source?.close(); if (retry) clearTimeout(retry); };
  }, [tracked, epoch, queryClient, setError, setIsLoading, resetStream, commitStreamToProcess]);

  const begin = useCallback(async (message: string, mode: AgentMode, modelId?: string, reasoningEffort: ReasoningEffort | null = null, skillIds: string[] = []) => {
    if (starting.current || useAppStore.getState().isLoading) return;
    starting.current = true;
    setIsLoading(true);
    setError(null);
    resetStream();
    setProcessSteps([]);
    const runId = crypto.randomUUID();
    remember({ workspaceId, runId });
    try {
      const run = await startAgentRun(workspaceId, { run_id: runId, user_message: message, session_id: sessionId || undefined, permission_mode: mode, model_id: modelId, reasoning_effort: reasoningEffort, skill_ids: skillIds });
      if (!current(workspaceId, sessionId)) return;
      const state = useAppStore.getState();
      state.addMessage({ id: `${runId}-user`, role: 'user', content: message, timestamp: new Date().toISOString() });
      if (!sessionId) state.setCurrentSession({ id: run.session_id, workspace_id: workspaceId === '-' ? null : workspaceId, created_at: new Date().toISOString() });
      setTracked({ workspaceId, sessionId: run.session_id, runId });
      void queryClient.invalidateQueries({ queryKey: ['sessions', workspaceId] });
      void queryClient.invalidateQueries({ queryKey: ['recent-sessions'] });
      return true;
    } catch (error) {
      if (!current(workspaceId, sessionId)) return;
      if (error instanceof ApiError && !error.isStateUnknown) {
        forget(runId);
        setIsLoading(false);
        setError(error.message);
      } else {
        // The known run ID allows a status check without submitting again.
        setUnknown(true);
        try {
          const run = await getAgentRun(workspaceId, runId);
          if (!current(workspaceId, sessionId)) return;
          if (!sessionId) useAppStore.getState().setCurrentSession({ id: run.session_id, workspace_id: run.workspace_id, created_at: run.created_at });
          setTracked({ workspaceId, sessionId: run.session_id, runId });
          return true;
        } catch { /* Keep the pending identifier for later recovery. */ }
      }
    } finally {
      starting.current = false;
      if (!current(workspaceId, sessionId) && !useAppStore.getState().currentSession) setIsLoading(false);
    }
  }, [workspaceId, sessionId, queryClient, setError, setIsLoading, resetStream]);

  const answer = useCallback(async (value: string | string[]) => {
    if (!tracked || answering.current) return;
    answering.current = true;
    setAnswerPending(true);
    setAnswerError(null);
    try {
      await answerAgentQuestion(tracked.workspaceId, tracked.runId, value);
      if (!current(tracked.workspaceId, tracked.sessionId)) return;
      setQuestion(null);
      setUnknown(false);
      setEpoch((n) => n + 1);
    } catch (error) {
      if (current(tracked.workspaceId, tracked.sessionId)) {
        if (error instanceof ApiError && error.isStateUnknown) {
          setQuestion(null);
          setUnknown(true);
          setError('回答状态未知，正在检查运行状态。');
        } else {
          setAnswerError(error instanceof Error ? error.message : '无法提交回答');
        }
        setEpoch((n) => n + 1);
      }
    } finally { answering.current = false; setAnswerPending(false); }
  }, [tracked, setError]);

  const cancel = useCallback(async () => {
    if (!tracked) return;
    try {
      await cancelAgentRun(tracked.workspaceId, tracked.runId);
      if (current(tracked.workspaceId, tracked.sessionId)) setEpoch((n) => n + 1);
    } catch (error) {
      if (current(tracked.workspaceId, tracked.sessionId)) setError(error instanceof Error ? error.message : '取消失败');
    }
  }, [tracked, setError]);

  const check = useCallback(async () => {
    if (tracked) { setEpoch((n) => n + 1); return; }
    try {
      let runId: string | null = null;
      if (sessionId) {
        runId = (await getActiveAgentRun(workspaceId, sessionId)).run_id;
      } else {
        const records = pendingRuns().filter((item) => item.workspaceId === workspaceId);
        runId = records[records.length - 1]?.runId || null;
      }
      if (!current(workspaceId, sessionId)) return;
      if (!runId) {
        setUnknown(false);
        setIsLoading(false);
        setError(null);
        return;
      }
      const run = await getAgentRun(workspaceId, runId);
      if (!current(workspaceId, sessionId)) return;
      if (!sessionId) useAppStore.getState().setCurrentSession({ id: run.session_id, workspace_id: run.workspace_id, created_at: run.created_at });
      setTracked({ workspaceId, sessionId: run.session_id, runId });
      setUnknown(false);
      setError(null);
    } catch {
      if (current(workspaceId, sessionId)) setError('仍无法确认运行状态，请稍后再次检查。');
    }
  }, [tracked, workspaceId, sessionId, setError, setIsLoading]);

  const recover = useCallback(async () => {
    if (!tracked) return;
    try {
      await recoverAgentRun(tracked.workspaceId, tracked.runId);
      if (current(tracked.workspaceId, tracked.sessionId)) {
        setError(null);
        setUnknown(false);
        setEpoch((n) => n + 1);
      }
    } catch (error) {
      if (current(tracked.workspaceId, tracked.sessionId)) setError(error instanceof Error ? error.message : '无法安全恢复');
    }
  }, [tracked, setError]);

  return { begin, answer, cancel, question, answerError, answerPending, streamText, processSteps, unknown, tracked, runMode, runModel, runEffort, check, recover };
}
