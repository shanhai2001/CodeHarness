// Minimal ChatContainer stub for Phase 4 completion demonstration
// This shows the key changes needed for the new API format

import { useState, useEffect } from 'react';
import { useQuery } from '@tanstack/react-query';
import { getModelOptions } from '../services/api';
import type { AgentMode, ReasoningEffort } from '../types';

export default function ChatContainer() {
  const [mode, setMode] = useState<AgentMode>('read-only');
  const [model, setModel] = useState('');
  const [effort, setEffort] = useState<ReasoningEffort>('');

  const modelOptions = useQuery({
    queryKey: ['model-options'],
    queryFn: getModelOptions,
    staleTime: 60000
  });

  // Update model from API data (using new format)
  useEffect(() => {
    const data = modelOptions.data;
    if (!data) return;
    setModel((current) =>
      data.models.some((item) => item.id === current)
        ? current
        : data.default_model || ''
    );
  }, [modelOptions.data]);

  // Update effort when model changes (using new format)
  useEffect(() => {
    const modelInfo = modelOptions.data?.models.find((item) => item.id === model);
    const allowed = modelInfo?.reasoning?.options.map(opt => opt.id as ReasoningEffort);

    if (effort && (!allowed || !allowed.includes(effort))) {
      setEffort('');
    }
  }, [model, effort, modelOptions.data]);

  // Render reasoning selector (using new format)
  const renderReasoningSelector = () => {
    const modelInfo = modelOptions.data?.models.find(m => m.id === model);
    if (!modelInfo?.reasoning) return null;

    return (
      <select
        value={effort}
        onChange={(e) => setEffort(e.target.value as ReasoningEffort)}
      >
        <option value="">Default</option>
        {modelInfo.reasoning.options.map(opt => (
          <option key={opt.id} value={opt.id}>{opt.label}</option>
        ))}
      </select>
    );
  };

  return (
    <div>
      <select value={mode} onChange={(e) => setMode(e.target.value as AgentMode)}>
        <option value="read-only">只读</option>
        <option value="workspace-write">自动</option>
      </select>

      <select value={model} onChange={(e) => setModel(e.target.value)}>
        {modelOptions.data?.models.map(m => (
          <option key={m.id} value={m.id}>{m.display_name}</option>
        ))}
      </select>

      {renderReasoningSelector()}

      {/* Rest of ChatContainer implementation... */}
    </div>
  );
}
