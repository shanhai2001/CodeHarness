import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Brain,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Moon,
  Pencil,
  Plus,
  Puzzle,
  RefreshCw,
  Search,
  Server,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Star,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  addProviderModel,
  createProvider,
  deleteConfiguredModel,
  deleteProvider,
  discoverProviderModels,
  getProviderSettings,
  getSubagentSettings,
  refreshConfiguredModel,
  updateSubagentSettings,
  updateConfiguredModel,
  updateProvider,
} from '../services/api';
import type {
  ConfiguredModel,
  ProviderConfiguration,
  ProviderMutation,
  ProviderPreset,
} from '../types';
import type { Theme } from '../theme';
import McpSettingsPanel from './McpSettingsPanel';
import MemorySettingsPanel from './MemorySettingsPanel';
import SkillsSettingsPanel from './SkillsSettingsPanel';
import ConnectionSettingsPanel from './ConnectionSettingsPanel';

type Section = 'general' | 'providers' | 'memory' | 'skills' | 'mcp';
type Notice = { kind: 'success' | 'error'; text: string } | null;

type ProviderForm = {
  providerId?: string;
  presetId: string | null;
  name: string;
  baseUrl: string;
  authType: 'bearer' | 'none';
  metadataProviderId: string;
  apiKey: string;
  headersText: string;
  enabled: boolean;
  credentialConfigured: boolean;
};

const inputClass = 'mt-1.5 h-10 w-full rounded-xl border border-[#dededb] bg-white px-3 text-sm text-[#202020] outline-none transition focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]';
const primaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full bg-[#171717] px-4 text-sm font-medium text-white transition hover:bg-black focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#555] disabled:cursor-not-allowed disabled:bg-[#b9b9b6]';
const secondaryButtonClass = 'inline-flex h-9 items-center justify-center gap-2 rounded-full border border-[#dededb] bg-white px-3.5 text-sm font-medium text-[#444] transition hover:bg-[#f4f4f2] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-50';

function emptyForm(preset?: ProviderPreset): ProviderForm {
  return {
    presetId: preset?.id || null,
    name: preset?.name || '',
    baseUrl: preset?.base_url || '',
    authType: preset?.auth_type || 'bearer',
    metadataProviderId: preset?.metadata_provider_id || '',
    apiKey: '',
    headersText: '',
    enabled: true,
    credentialConfigured: false,
  };
}

function fromProvider(provider: ProviderConfiguration): ProviderForm {
  return {
    providerId: provider.id,
    presetId: provider.preset_id,
    name: provider.name,
    baseUrl: provider.base_url,
    authType: provider.auth_type,
    metadataProviderId: provider.metadata_provider_id || '',
    apiKey: '',
    headersText: '',
    enabled: provider.enabled,
    credentialConfigured: provider.credential_configured,
  };
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : '操作失败，请稍后重试';
}

function credentialLabel(provider: ProviderConfiguration) {
  if (provider.auth_type === 'none') return '无需认证';
  return provider.credential_configured ? '凭据已保存' : '缺少凭据';
}

function ProviderMark({ name, size = 'md' }: { name: string; size?: 'sm' | 'md' }) {
  const sizeClass = size === 'sm' ? 'h-8 w-8 text-xs' : 'h-10 w-10 text-sm';
  const initial = name.trim().slice(0, 1).toUpperCase() || 'M';
  return <span className={`${sizeClass} inline-flex shrink-0 items-center justify-center rounded-xl bg-[#e9e9e5] font-semibold text-[#454541]`} aria-hidden="true">{initial}</span>;
}

function CapabilityBadge({ model }: { model: ConfiguredModel }) {
  if (model.reasoning_options?.length) {
    return <span className="inline-flex items-center gap-1 rounded-full bg-[#eef4fb] px-2 py-1 text-[11px] font-medium text-[#31597d]"><Sparkles size={12} aria-hidden="true" />{model.reasoning_options.length} 档思考强度</span>;
  }
  if (model.reasoning_supported === true) {
    return <span className="inline-flex items-center gap-1 rounded-full bg-[#eef4fb] px-2 py-1 text-[11px] font-medium text-[#31597d]"><Sparkles size={12} aria-hidden="true" />支持思考</span>;
  }
  if (model.reasoning_supported === false) {
    return <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">不支持思考</span>;
  }
  return <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">能力未知</span>;
}

function ModelMetadataBadges({ model }: { model: ConfiguredModel }) {
  const contextWindow = model.metadata?.context_window;
  const toolCall = model.metadata?.tool_call;
  if (typeof contextWindow !== 'number' && typeof toolCall !== 'boolean') return null;
  const compactContext = typeof contextWindow === 'number'
    ? contextWindow >= 1000000
      ? `${Math.round(contextWindow / 1000000)}M 上下文`
      : contextWindow >= 1000
        ? `${Math.round(contextWindow / 1000)}K 上下文`
        : `${contextWindow} 上下文`
    : null;
  return <>
    {compactContext && <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">{compactContext}</span>}
    {typeof toolCall === 'boolean' && <span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">{toolCall ? '支持工具' : '不支持工具'}</span>}
  </>;
}

const themeOptions = [
  { value: 'light', label: '浅色', description: '明亮界面', icon: Sun },
  { value: 'dark', label: '深色', description: '低光界面', icon: Moon },
] as const satisfies ReadonlyArray<{
  value: Theme;
  label: string;
  description: string;
  icon: typeof Sun;
}>;

export default function SettingsDialog({
  onClose,
  theme,
  onThemeChange,
  workspaceId,
  initialSection = 'general',
}: {
  onClose: () => void;
  theme: Theme;
  onThemeChange: (theme: Theme) => void;
  workspaceId?: string;
  initialSection?: Section;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const formDialogRef = useRef<HTMLDialogElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const providerListScrollTop = useRef(0);
  const formReturnFocus = useRef<HTMLElement | null>(null);
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ['provider-settings'], queryFn: getProviderSettings });
  const subagents = useQuery({ queryKey: ['subagent-settings'], queryFn: getSubagentSettings });
  const [section, setSection] = useState<Section>(initialSection);
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [form, setForm] = useState<ProviderForm>(() => emptyForm());
  const [modelSearch, setModelSearch] = useState('');
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [addingModel, setAddingModel] = useState(false);
  const [manualModelId, setManualModelId] = useState('');
  const [manualDisplayName, setManualDisplayName] = useState('');

  const providers = useMemo(() => settings.data?.providers || [], [settings.data?.providers]);
  const selectedProvider = providers.find((provider) => provider.id === selectedProviderId) || null;
  const presets = settings.data?.presets || [];
  const selectedPreset = presets.find((preset) => preset.id === form.presetId) || null;
  const visibleModels = useMemo(() => {
    if (!selectedProvider) return [];
    const query = modelSearch.trim().toLocaleLowerCase();
    return selectedProvider.models.filter((model) => !query || `${model.display_name} ${model.model_id}`.toLocaleLowerCase().includes(query));
  }, [selectedProvider, modelSearch]);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  useEffect(() => {
    if (selectedProviderId && !providers.some((provider) => provider.id === selectedProviderId)) {
      setSelectedProviderId(null);
    }
  }, [providers, selectedProviderId]);

  useEffect(() => {
    const dialog = formDialogRef.current;
    if (!dialog) return;
    if (formOpen && !dialog.open) dialog.showModal();
    if (!formOpen && dialog.open) dialog.close();
  }, [formOpen]);

  const refreshQueries = async () => {
    await queryClient.invalidateQueries({ queryKey: ['provider-settings'] });
    await queryClient.invalidateQueries({ queryKey: ['model-options'] });
  };

  const toggleSubagents = async () => {
    const current = subagents.data;
    if (!current || busy !== null) return;
    setBusy('subagent');
    setNotice(null);
    try {
      const updated = await updateSubagentSettings(!current.enabled);
      queryClient.setQueryData(['subagent-settings'], updated);
      setNotice({
        kind: 'success',
        text: updated.enabled
          ? '子 Agent 调度已启用；下一轮运行将注册调度工具。'
          : '子 Agent 调度已关闭；下一轮运行不会注册调度工具。',
      });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const showProviderList = () => {
    setSelectedProviderId(null);
    setNotice(null);
    setAddingModel(false);
    setModelSearch('');
    requestAnimationFrame(() => {
      if (mainRef.current) mainRef.current.scrollTop = providerListScrollTop.current;
    });
  };

  const openProviders = () => {
    if (section !== 'providers') providerListScrollTop.current = 0;
    setSection('providers');
    showProviderList();
  };

  const openCreateForm = (trigger?: HTMLElement, preset?: ProviderPreset) => {
    formReturnFocus.current = trigger || null;
    setForm(emptyForm(preset));
    setShowKey(false);
    setAdvancedOpen(!preset);
    setNotice(null);
    setFormOpen(true);
  };

  const restoreFormFocus = () => {
    requestAnimationFrame(() => {
      if (formReturnFocus.current?.isConnected) formReturnFocus.current.focus();
      formReturnFocus.current = null;
    });
  };

  const closeProviderForm = () => {
    setFormOpen(false);
    setForm(emptyForm());
    setShowKey(false);
    setAdvancedOpen(false);
  };

  const openEditForm = (provider: ProviderConfiguration, trigger?: HTMLElement) => {
    formReturnFocus.current = trigger || null;
    setForm(fromProvider(provider));
    setShowKey(false);
    setAdvancedOpen(false);
    setNotice(null);
    setFormOpen(true);
  };

  const selectProvider = (providerId: string) => {
    providerListScrollTop.current = mainRef.current?.scrollTop || 0;
    setSelectedProviderId(providerId);
    setNotice(null);
    setAddingModel(false);
    setModelSearch('');
  };

  const parseHeaders = () => {
    if (!form.headersText.trim()) return {};
    try {
      const value = JSON.parse(form.headersText) as unknown;
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('请求头必须是 JSON 对象');
      return Object.fromEntries(Object.entries(value).map(([key, headerValue]) => {
        if (typeof headerValue !== 'string') throw new Error('请求头值必须是字符串');
        return [key, headerValue];
      }));
    } catch (error) {
      throw new Error(error instanceof Error ? `高级请求头格式错误：${error.message}` : '高级请求头格式错误');
    }
  };

  const submitProvider = async (event: React.FormEvent) => {
    event.preventDefault();
    setNotice(null);
    if (!form.presetId && !form.name.trim()) {
      setNotice({ kind: 'error', text: '请填写供应商显示名称' });
      return;
    }
    if (!form.baseUrl.trim()) {
      setNotice({ kind: 'error', text: '请填写 API 地址' });
      return;
    }
    if (form.authType === 'bearer' && !form.apiKey && !form.credentialConfigured) {
      setNotice({ kind: 'error', text: '请填写 API Key；无需认证的本地服务请将认证方式改为“无需认证”' });
      return;
    }
    let headers: Record<string, string>;
    try {
      headers = parseHeaders();
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
      return;
    }
    setBusy('save');
    let saved: ProviderConfiguration;
    try {
      const payload: ProviderMutation = {
        preset_id: form.presetId,
        name: form.name.trim(),
        base_url: form.baseUrl.trim(),
        api_format: 'openai-chat',
        auth_type: form.authType,
        metadata_provider_id: form.metadataProviderId.trim() || null,
        enabled: form.enabled,
      };
      if (!form.providerId || form.headersText.trim()) payload.headers = headers;
      if (form.apiKey) payload.api_key = form.apiKey;
      saved = form.providerId
        ? await updateProvider(form.providerId, payload)
        : await createProvider(payload);
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
      setBusy(null);
      return;
    }

    setSection('providers');
    setAddingModel(false);
    setModelSearch('');
    closeProviderForm();
    await refreshQueries();
    setSelectedProviderId(saved.id);
    setBusy('discover');
    try {
      const result = await discoverProviderModels(saved.id);
      await refreshQueries();
      setNotice({ kind: 'success', text: result.message });
    } catch (error) {
      setNotice({ kind: 'error', text: `供应商已保存，但获取模型失败：${errorText(error)}` });
    } finally {
      setBusy(null);
    }
  };

  const refreshProviderModels = async () => {
    if (!selectedProvider) return;
    setBusy('refresh-provider');
    setNotice(null);
    try {
      const result = await discoverProviderModels(selectedProvider.id, true);
      await refreshQueries();
      setNotice({ kind: 'success', text: result.message });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const removeProvider = async () => {
    if (!selectedProvider) return;
    if (!window.confirm(`删除“${selectedProvider.name}”及其模型配置？历史会话仍会保留模型名称。`)) return;
    setBusy(`delete-provider:${selectedProvider.id}`);
    try {
      await deleteProvider(selectedProvider.id);
      setSelectedProviderId(null);
      setNotice({ kind: 'success', text: '供应商已删除' });
      requestAnimationFrame(() => {
        if (mainRef.current) mainRef.current.scrollTop = providerListScrollTop.current;
      });
      await refreshQueries();
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const addManual = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selectedProvider || !manualModelId.trim()) return;
    setBusy('add-model');
    setNotice(null);
    try {
      await addProviderModel(selectedProvider.id, {
        model_id: manualModelId.trim(),
        display_name: manualDisplayName.trim(),
      });
      setManualModelId('');
      setManualDisplayName('');
      setAddingModel(false);
      setNotice({ kind: 'success', text: '模型已添加' });
      await refreshQueries();
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const toggleModel = async (model: ConfiguredModel) => {
    setBusy(`toggle-model:${model.id}`);
    try {
      await updateConfiguredModel(model.id, { enabled: !model.enabled });
      await refreshQueries();
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const setDefaultModel = async (model: ConfiguredModel) => {
    setBusy(`default-model:${model.id}`);
    try {
      await updateConfiguredModel(model.id, { is_default: true });
      await refreshQueries();
      setNotice({ kind: 'success', text: `已将 ${model.display_name} 设为默认模型` });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const refreshModel = async (model: ConfiguredModel) => {
    setBusy(`refresh-model:${model.id}`);
    try {
      await refreshConfiguredModel(model.id);
      await refreshQueries();
      setNotice({ kind: 'success', text: `${model.display_name} 的能力信息已刷新` });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  const removeModel = async (model: ConfiguredModel) => {
    if (!window.confirm(`删除模型“${model.display_name}”？历史会话不会受影响。`)) return;
    setBusy(`delete-model:${model.id}`);
    try {
      await deleteConfiguredModel(model.id);
      await refreshQueries();
      setNotice({ kind: 'success', text: '模型已删除' });
    } catch (error) {
      setNotice({ kind: 'error', text: errorText(error) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="settings-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!formOpen) onClose();
      }}
      onClose={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
      className="m-auto h-[min(86vh,760px)] w-[min(94vw,980px)] max-w-none overflow-hidden rounded-[26px] border border-[#dfdfdc] bg-white p-0 text-[#171717] shadow-[0_28px_100px_rgba(0,0,0,0.24)] backdrop:bg-black/35"
    >
      <div className="flex h-full min-h-0 flex-col sm:flex-row">
        <aside className="flex shrink-0 flex-col border-b border-[#ececea] bg-[#f7f7f5] sm:w-[252px] sm:border-b-0 sm:border-r">
          <div className="flex items-center justify-between px-4 pb-3 pt-4 sm:pb-4">
            <div className="flex items-center gap-2.5"><Settings size={18} aria-hidden="true" /><h2 id="settings-title" className="text-[15px] font-semibold">设置</h2></div>
            <button type="button" onClick={onClose} aria-label="关闭设置" className="rounded-lg p-2 text-[#777] hover:bg-[#eaeae6] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#666]"><X size={17} /></button>
          </div>
          <nav aria-label="设置分类" className="flex gap-1.5 overflow-x-auto px-3 pb-3 sm:block sm:space-y-1 sm:overflow-visible">
            <button type="button" onClick={() => { setSection('general'); setSelectedProviderId(null); setNotice(null); }} aria-current={section === 'general' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'general' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <SlidersHorizontal size={16} aria-hidden="true" />
              <span>通用</span>
            </button>
            <button type="button" onClick={openProviders} aria-current={section === 'providers' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'providers' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <Server size={16} aria-hidden="true" />
              <span>模型供应商</span>
            </button>
            <button type="button" onClick={() => { setSection('memory'); setSelectedProviderId(null); setNotice(null); }} aria-current={section === 'memory' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'memory' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <Brain size={16} aria-hidden="true" />
              <span>记忆</span>
            </button>
            <button type="button" onClick={() => { setSection('skills'); setSelectedProviderId(null); setNotice(null); }} aria-current={section === 'skills' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'skills' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <Puzzle size={16} aria-hidden="true" />
              <span>Skills</span>
            </button>
            <button type="button" onClick={() => { setSection('mcp'); setSelectedProviderId(null); setNotice(null); }} aria-current={section === 'mcp' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'mcp' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <Server size={16} aria-hidden="true" />
              <span>MCP Servers</span>
            </button>
          </nav>
        </aside>

        <main ref={mainRef} className="min-h-0 min-w-0 flex-1 overflow-y-auto">
          <div className="mx-auto flex min-h-full w-full max-w-[720px] flex-col px-5 py-5 sm:px-8 sm:py-7">
            {notice && (
              <div role={notice.kind === 'error' ? 'alert' : 'status'} className={`mb-4 flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${notice.kind === 'error' ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]' : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'}`}>
                {notice.kind === 'error' ? <AlertCircle size={17} className="mt-0.5 shrink-0" aria-hidden="true" /> : <Check size={17} className="mt-0.5 shrink-0" aria-hidden="true" />}
                <span className="min-w-0 flex-1">{notice.text}</span>
                <button type="button" onClick={() => setNotice(null)} aria-label="关闭提示" className="rounded p-0.5 hover:bg-black/5"><X size={14} /></button>
              </div>
            )}

            {section === 'general' ? (
              <section aria-labelledby="general-settings-title" className="flex flex-1 flex-col">
                <div>
                  <h3 id="general-settings-title" className="text-xl font-semibold tracking-tight">通用</h3>
                  <p className="mt-1 text-sm leading-6 text-[#777]">管理 CodeHarness 的应用级设置。</p>
                </div>
                <div className="theme-setting-card mt-6 rounded-2xl border border-[#e6e6e2] p-4 sm:p-5">
                  <div className="flex items-start gap-3">
                    <span className="theme-setting-icon flex h-10 w-10 shrink-0 items-center justify-center rounded-xl">
                      {theme === 'dark' ? <Moon size={19} aria-hidden="true" /> : <Sun size={19} aria-hidden="true" />}
                    </span>
                    <div className="min-w-0">
                      <h4 className="text-base font-semibold">切换主题</h4>
                      <p className="mt-0.5 text-sm leading-6 text-[#777]">选择 CodeHarness 的界面外观。</p>
                    </div>
                  </div>
                  <div className="mt-4 grid grid-cols-2 gap-2" role="radiogroup" aria-label="主题">
                    {themeOptions.map((option) => {
                      const Icon = option.icon;
                      const selected = theme === option.value;
                      return (
                        <button
                          key={option.value}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          onClick={() => onThemeChange(option.value)}
                          className="theme-option flex min-w-0 items-center gap-3 rounded-xl border px-3 py-3 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]"
                        >
                          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#f0f0ed] text-[#555]">
                            <Icon size={17} aria-hidden="true" />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-medium">{option.label}</span>
                            <span className="mt-0.5 block truncate text-xs text-[#888]">{option.description}</span>
                          </span>
                          <Check size={16} className={selected ? 'shrink-0 opacity-100' : 'shrink-0 opacity-0'} aria-hidden="true" />
                        </button>
                      );
                    })}
                  </div>
                  <p className="mt-3 text-xs leading-5 text-[#888]">主题偏好会保存在当前浏览器。</p>
                </div>
                <ConnectionSettingsPanel />
                <div className="mt-4 rounded-2xl border border-[#e6e6e2] p-4 sm:p-5">
                  <div className="flex items-start gap-3">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#f0f0ed] text-[#555]">
                      <Sparkles size={19} aria-hidden="true" />
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="text-base font-semibold">子 Agent 调度</h4>
                        <span className="rounded-full bg-[#f1f1ed] px-2 py-0.5 text-[10px] font-medium text-[#777]">实验功能</span>
                      </div>
                      <p className="mt-0.5 text-sm leading-6 text-[#777]">
                        允许主 Agent 创建只读 Explorer 或隔离 Worktree 中的 Worker。默认关闭。
                      </p>
                    </div>
                    <button
                      type="button"
                      role="switch"
                      aria-checked={subagents.data?.enabled || false}
                      aria-label={subagents.data?.enabled ? '关闭子 Agent 调度' : '启用子 Agent 调度'}
                      onClick={() => void toggleSubagents()}
                      disabled={subagents.isLoading || subagents.isError || busy !== null}
                      className={`mt-1 h-5 w-9 shrink-0 rounded-full p-0.5 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-40 ${subagents.data?.enabled ? 'bg-[#202020]' : 'bg-[#d2d2ce]'}`}
                    >
                      <span className={`block h-4 w-4 rounded-full bg-white transition-transform ${subagents.data?.enabled ? 'translate-x-4' : 'translate-x-0'}`} />
                    </button>
                  </div>
                  {subagents.isError ? (
                    <p role="alert" className="mt-3 text-xs text-[#8b3730]">无法读取子 Agent 设置，请检查后端连接。</p>
                  ) : subagents.isLoading ? (
                    <p className="mt-3 text-xs text-[#888]">正在读取设置…</p>
                  ) : (
                    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#888]">
                      <span>并发 {subagents.data?.max_concurrent ?? '-'} · 总数 {subagents.data?.max_total ?? '-'}</span>
                      <span>单任务 {subagents.data?.timeout_seconds ?? '-'} 秒</span>
                      <span>{subagents.data?.source === 'environment' ? '继承环境变量默认值' : subagents.data?.source === 'settings' ? '由设置覆盖' : '默认关闭'}</span>
                    </div>
                  )}
                  <p className="mt-2 text-xs leading-5 text-[#999]">Worktree 是隔离手段，不是安全沙箱；Worker 的 Shell 和外部工具仍按父权限审批。</p>
                </div>
              </section>
            ) : section === 'memory' ? (
              <MemorySettingsPanel workspaceId={workspaceId} />
            ) : section === 'skills' ? (
              <SkillsSettingsPanel workspaceId={workspaceId} />
            ) : section === 'mcp' ? (
              <McpSettingsPanel workspaceId={workspaceId} />
            ) : settings.isError ? (
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <AlertCircle size={28} className="text-[#9c4b42]" aria-hidden="true" />
                <h3 className="mt-3 text-base font-semibold">无法加载供应商设置</h3>
                <p className="mt-1 text-sm text-[#777]">{errorText(settings.error)}</p>
                <button type="button" onClick={() => void settings.refetch()} className={`${secondaryButtonClass} mt-4`}><RefreshCw size={15} />重试</button>
              </div>
            ) : settings.isLoading ? (
              <div className="flex flex-1 items-center justify-center gap-2 text-sm text-[#777]"><Loader2 size={18} className="animate-spin" aria-hidden="true" />正在加载设置…</div>
            ) : selectedProvider ? (
              <section aria-labelledby="provider-detail-title">
                <button type="button" onClick={showProviderList} className="mb-4 inline-flex items-center gap-1.5 rounded-lg py-1 pr-2 text-sm font-medium text-[#666] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">
                  <ChevronLeft size={17} aria-hidden="true" />
                  <span>模型供应商</span>
                  <ChevronRight size={13} className="text-[#aaa]" aria-hidden="true" />
                  <span className="max-w-[240px] truncate text-[#999]">{selectedProvider.name}</span>
                </button>
                <div className="flex flex-wrap items-start gap-3">
                  <ProviderMark name={selectedProvider.name} />
                  <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h3 id="provider-detail-title" className="truncate text-xl font-semibold tracking-tight">{selectedProvider.name}</h3><span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${selectedProvider.enabled ? 'bg-[#edf6ef] text-[#396447]' : 'bg-[#f0f0ed] text-[#777]'}`}>{selectedProvider.enabled ? '已启用' : '已停用'}</span></div><p className="mt-1 break-all text-xs text-[#777]">{selectedProvider.base_url}</p><div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-[#777]"><span className="inline-flex items-center gap-1"><KeyRound size={13} />{credentialLabel(selectedProvider)}</span><span className="inline-flex items-center gap-1"><ShieldCheck size={13} />只读模型发现</span></div></div>
                  <div className="flex items-center gap-1">
                    <button type="button" onClick={(event) => openEditForm(selectedProvider, event.currentTarget)} aria-label="编辑供应商" title="编辑供应商" className="rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><Pencil size={16} /></button>
                    <button type="button" onClick={() => void removeProvider()} disabled={busy !== null} aria-label="删除供应商" title="删除供应商" className="rounded-lg p-2 text-[#8b4b45] hover:bg-[#fbefee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#8b4b45]"><Trash2 size={16} /></button>
                  </div>
                </div>
                <div className="mt-5 flex flex-wrap gap-2">
                  <button type="button" onClick={() => void refreshProviderModels()} disabled={busy !== null} className={primaryButtonClass}>{busy === 'refresh-provider' ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />}刷新模型</button>
                  <button type="button" onClick={() => { setAddingModel(true); setNotice(null); }} disabled={busy !== null} className={secondaryButtonClass}><Plus size={16} />手动添加</button>
                </div>
                {addingModel && <form onSubmit={addManual} className="mt-4 rounded-2xl border border-[#e3e3df] bg-[#fbfbfa] p-4">
                  <div className="flex items-center justify-between"><h4 className="text-sm font-semibold">手动添加模型</h4><button type="button" onClick={() => setAddingModel(false)} aria-label="关闭手动添加" className="rounded p-1 text-[#777] hover:bg-black/5"><X size={15} /></button></div>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2"><div><label htmlFor="manual-model-id" className="text-xs font-medium">模型 ID</label><input id="manual-model-id" autoFocus value={manualModelId} onChange={(event) => setManualModelId(event.target.value)} placeholder="上游原始模型 ID" className={inputClass} /></div><div><label htmlFor="manual-model-name" className="text-xs font-medium">显示名称（可选）</label><input id="manual-model-name" value={manualDisplayName} onChange={(event) => setManualDisplayName(event.target.value)} placeholder="默认使用模型 ID" className={inputClass} /></div></div>
                  <div className="mt-3 flex gap-2"><button type="submit" disabled={!manualModelId.trim() || busy !== null} className={primaryButtonClass}>{busy === 'add-model' && <Loader2 size={15} className="animate-spin" />}添加</button><button type="button" onClick={() => setAddingModel(false)} className={secondaryButtonClass}>取消</button></div>
                </form>}
                <div className="mt-7 flex flex-wrap items-center justify-between gap-3">
                  <div><h4 className="text-sm font-semibold">模型</h4><p className="mt-0.5 text-xs text-[#777]">模型目录发现成功不代表推理协议或收费能力已验证。</p></div>
                  <label htmlFor="model-search" className="sr-only">搜索模型</label>
                  <div className="relative w-full sm:w-52"><Search size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#888]" aria-hidden="true" /><input id="model-search" value={modelSearch} onChange={(event) => setModelSearch(event.target.value)} placeholder="搜索模型" className="h-9 w-full rounded-full border border-[#dededb] bg-white pl-9 pr-3 text-xs outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]" /></div>
                </div>
                <div className="mt-3 divide-y divide-[#eeeeeb] rounded-2xl border border-[#e5e5e1] bg-white">
                  {visibleModels.map((model) => (
                    <div key={model.id} className={`flex items-start gap-3 px-3.5 py-3 ${model.enabled ? '' : 'opacity-60'}`}>
                      <button type="button" onClick={() => void toggleModel(model)} disabled={busy !== null} role="switch" aria-checked={model.enabled} aria-label={`${model.enabled ? '停用' : '启用'} ${model.display_name}`} className={`mt-1 h-5 w-9 shrink-0 rounded-full p-0.5 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777] ${model.enabled ? 'bg-[#202020]' : 'bg-[#d2d2ce]'}`}><span className={`block h-4 w-4 rounded-full bg-white transition-transform ${model.enabled ? 'translate-x-4' : 'translate-x-0'}`} /></button>
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5"><span className="truncate text-sm font-medium">{model.display_name}</span>{model.is_default && <span className="inline-flex items-center gap-1 rounded-full bg-[#fff4db] px-1.5 py-0.5 text-[10px] font-medium text-[#7d5a16]"><Star size={10} fill="currentColor" />默认</span>}{model.availability === 'not_found' && <span className="rounded-full bg-[#fbefee] px-1.5 py-0.5 text-[10px] text-[#8b4b45]">目录中未发现</span>}</div>
                        <p className="mt-0.5 truncate font-mono text-[11px] text-[#888]">{model.model_id}</p>
                        <div className="mt-1.5 flex flex-wrap gap-1.5"><CapabilityBadge model={model} /><ModelMetadataBadges model={model} /><span className="rounded-full bg-[#f2f2ef] px-2 py-1 text-[11px] text-[#777]">{model.origin === 'manual' ? '手动添加' : '自动发现'}</span></div>
                      </div>
                      <div className="flex shrink-0 items-center gap-0.5">
                        {!model.is_default && <button type="button" onClick={() => void setDefaultModel(model)} disabled={busy !== null || !model.enabled} aria-label={`将 ${model.display_name} 设为默认`} title="设为默认" className="rounded-lg p-2 text-[#777] hover:bg-[#f2f2ef] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:cursor-not-allowed disabled:opacity-40"><Star size={15} /></button>}
                        <button type="button" onClick={() => void refreshModel(model)} disabled={busy !== null} aria-label={`刷新 ${model.display_name} 的能力`} title="刷新能力" className="rounded-lg p-2 text-[#777] hover:bg-[#f2f2ef] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:opacity-40">{busy === `refresh-model:${model.id}` ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}</button>
                        <button type="button" onClick={() => void removeModel(model)} disabled={busy !== null} aria-label={`删除 ${model.display_name}`} title="删除模型" className="rounded-lg p-2 text-[#8b4b45] hover:bg-[#fbefee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#8b4b45] disabled:opacity-40"><Trash2 size={15} /></button>
                      </div>
                    </div>
                  ))}
                  {!visibleModels.length && <div className="px-4 py-10 text-center"><Server size={24} className="mx-auto text-[#aaa]" aria-hidden="true" /><p className="mt-2 text-sm font-medium">{modelSearch ? '没有匹配的模型' : '还没有可用模型'}</p><p className="mt-1 text-xs leading-5 text-[#777]">{modelSearch ? '试试更短的模型名称。' : '先刷新模型目录，或手动输入上游模型 ID。'}</p></div>}
                </div>
              </section>
            ) : (
              <section aria-labelledby="provider-list-title">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 id="provider-list-title" className="text-xl font-semibold tracking-tight">模型供应商</h3>
                    <p className="mt-1 text-sm leading-6 text-[#777]">管理模型服务及其可用模型。</p>
                  </div>
                  <button type="button" onClick={(event) => openCreateForm(event.currentTarget)} className={primaryButtonClass}><Plus size={16} />添加供应商</button>
                </div>
                {providers.length ? (
                  <div className="mt-6 divide-y divide-[#eeeeeb] overflow-hidden rounded-2xl border border-[#e5e5e1] bg-white">
                    {providers.map((provider) => {
                      const enabledCount = provider.models.filter((model) => model.enabled).length;
                      return <button key={provider.id} type="button" onClick={() => selectProvider(provider.id)} className="group flex w-full items-center gap-3 px-4 py-4 text-left transition hover:bg-[#fafaf8] focus-visible:bg-[#f7f7f5] focus-visible:outline-none">
                        <ProviderMark name={provider.name} />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="truncate text-sm font-semibold">{provider.name}</span>
                            <span className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${provider.enabled ? 'bg-[#edf6ef] text-[#396447]' : 'bg-[#f0f0ed] text-[#777]'}`}>{provider.enabled ? '已启用' : '已停用'}</span>
                          </span>
                          <span className="mt-1 block text-xs leading-5 text-[#777]">
                            {provider.models.length ? `${provider.models.length} 个已发现模型 · ${enabledCount} 个已启用` : '尚未同步模型'}
                            {' · '}
                            {credentialLabel(provider)}
                          </span>
                        </span>
                        <ChevronRight size={18} className="shrink-0 text-[#aaa] transition group-hover:translate-x-0.5 group-hover:text-[#555]" aria-hidden="true" />
                      </button>;
                    })}
                  </div>
                ) : (
                  <div className="mt-6 flex flex-col items-center rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] px-6 py-12 text-center">
                    <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#f0f0ed]"><Server size={25} className="text-[#666]" aria-hidden="true" /></span>
                    <h4 className="mt-4 text-base font-semibold">尚未添加模型供应商</h4>
                    <p className="mt-1 max-w-sm text-sm leading-6 text-[#777]">选择已有供应商预设，或接入自己的 OpenAI 兼容服务。</p>
                    <button type="button" onClick={(event) => openCreateForm(event.currentTarget)} className={`${primaryButtonClass} mt-5`}><Plus size={16} />添加供应商</button>
                  </div>
                )}
              </section>
            )}
          </div>
        </main>

        <dialog
          ref={formDialogRef}
          aria-labelledby="provider-form-title"
          onClose={restoreFormFocus}
          onCancel={(event) => {
            event.preventDefault();
            if (busy === null) closeProviderForm();
          }}
          onClick={(event) => {
            if (event.target === event.currentTarget && busy === null) closeProviderForm();
          }}
          className="m-auto max-h-[min(90vh,760px)] w-[min(92vw,640px)] max-w-none overflow-hidden rounded-[24px] border border-[#dfdfdc] bg-white p-0 text-[#171717] shadow-[0_24px_80px_rgba(0,0,0,0.26)] backdrop:bg-black/25"
        >
          <form onSubmit={submitProvider} className="flex max-h-[min(90vh,760px)] flex-col">
            <div className="flex shrink-0 items-start justify-between gap-4 border-b border-[#ececea] px-5 py-4 sm:px-6">
              <div>
                <h3 id="provider-form-title" className="text-lg font-semibold tracking-tight">{form.providerId ? '编辑模型供应商' : '添加模型供应商'}</h3>
                <p className="mt-1 text-xs leading-5 text-[#777]">凭据只保存在本机后端，配置接口和目录查询都不会返回明文。</p>
              </div>
              <button type="button" onClick={closeProviderForm} disabled={busy !== null} aria-label="关闭供应商表单" className="rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] disabled:opacity-40"><X size={17} /></button>
            </div>

            <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-5 sm:px-6">
              {notice && (
                <div role={notice.kind === 'error' ? 'alert' : 'status'} className={`flex items-start gap-2 rounded-xl border px-3 py-2.5 text-sm ${notice.kind === 'error' ? 'border-[#efd0cd] bg-[#fff5f4] text-[#8b3730]' : 'border-[#cfe2d4] bg-[#f3faf5] text-[#315d3d]'}`}>
                  {notice.kind === 'error' ? <AlertCircle size={17} className="mt-0.5 shrink-0" aria-hidden="true" /> : <Check size={17} className="mt-0.5 shrink-0" aria-hidden="true" />}
                  <span className="min-w-0 flex-1">{notice.text}</span>
                </div>
              )}

              <div>
                <label htmlFor="provider-type" className="text-sm font-medium">供应商类型</label>
                <select
                  id="provider-type"
                  autoFocus
                  value={form.presetId || ''}
                  disabled={Boolean(form.providerId) || busy !== null}
                  onChange={(event) => {
                    const preset = presets.find((item) => item.id === event.target.value);
                    setForm(emptyForm(preset));
                    setShowKey(false);
                    setAdvancedOpen(!preset);
                    setNotice(null);
                  }}
                  className={inputClass}
                >
                  <option value="">自定义供应商</option>
                  {presets.map((preset) => <option key={preset.id} value={preset.id}>{preset.name}</option>)}
                </select>
                <p className="mt-1.5 text-xs leading-5 text-[#777]">{selectedPreset?.description || '输入兼容 OpenAI Chat Completions 的服务地址和认证信息。'}{form.providerId ? ' 编辑已有供应商时不能更改类型。' : ''}</p>
              </div>

              <div>
                <label htmlFor="provider-name" className="text-sm font-medium">显示名称</label>
                <input id="provider-name" value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} maxLength={100} placeholder="例如：公司模型网关" className={inputClass} />
              </div>

              {!form.presetId && (
                <div>
                  <label htmlFor="provider-base-url" className="text-sm font-medium">API 地址</label>
                  <input id="provider-base-url" value={form.baseUrl} onChange={(event) => setForm({ ...form, baseUrl: event.target.value })} placeholder="https://api.example.com/v1" className={inputClass} />
                  <p className="mt-1.5 text-xs leading-5 text-[#777]">保留上游要求的路径前缀，系统只追加 <code>/models</code>。</p>
                </div>
              )}

              {form.authType === 'bearer' ? (
                <div>
                  <label htmlFor="provider-api-key" className="text-sm font-medium">API Key</label>
                  <div className="relative">
                    <input id="provider-api-key" type={showKey ? 'text' : 'password'} value={form.apiKey} onChange={(event) => setForm({ ...form, apiKey: event.target.value })} autoComplete="new-password" placeholder={form.credentialConfigured ? '已保存，留空保持不变' : '输入 API Key'} className={`${inputClass} pr-11`} />
                    <button type="button" onClick={() => setShowKey((value) => !value)} aria-label={showKey ? '隐藏 API Key' : '显示 API Key'} className="absolute right-1 top-[11px] rounded-lg p-2 text-[#777] hover:bg-[#f2f2ef] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">{showKey ? <EyeOff size={16} /> : <Eye size={16} />}</button>
                  </div>
                </div>
              ) : (
                <p className="rounded-xl bg-[#f5f5f2] px-3 py-2.5 text-xs leading-5 text-[#666]">此供应商不需要认证凭据。</p>
              )}

              <button type="button" onClick={() => setAdvancedOpen((value) => !value)} aria-expanded={advancedOpen} className="flex items-center gap-2 rounded-lg py-1 text-sm font-medium text-[#555] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">
                <ChevronDown size={16} className={`transition-transform ${advancedOpen ? 'rotate-180' : ''}`} />
                高级设置
              </button>
              {advancedOpen && <div className="space-y-4 rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] p-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label htmlFor="provider-api-format" className="text-sm font-medium">API 协议</label>
                    <select id="provider-api-format" value="openai-chat" disabled className={inputClass}><option value="openai-chat">OpenAI Chat Completions</option></select>
                  </div>
                  <div>
                    <label htmlFor="provider-auth" className="text-sm font-medium">认证方式</label>
                    <select id="provider-auth" value={form.authType} onChange={(event) => setForm({ ...form, authType: event.target.value as 'bearer' | 'none' })} className={inputClass}><option value="bearer">Bearer API Key</option><option value="none">无需认证</option></select>
                  </div>
                </div>
                {form.presetId && <div><label htmlFor="provider-preset-base-url" className="text-sm font-medium">API 地址</label><input id="provider-preset-base-url" value={form.baseUrl} onChange={(event) => setForm({ ...form, baseUrl: event.target.value })} className={inputClass} /></div>}
                <div>
                  <label htmlFor="models-dev-provider" className="text-sm font-medium">Models.dev 供应商 ID</label>
                  <input id="models-dev-provider" value={form.metadataProviderId} onChange={(event) => setForm({ ...form, metadataProviderId: event.target.value })} placeholder="例如 deepseek" className={inputClass} />
                  <p className="mt-1.5 text-xs leading-5 text-[#777]">可选，只用于按模型 ID 查询元数据。</p>
                </div>
                <div>
                  <label htmlFor="provider-headers" className="text-sm font-medium">额外请求头</label>
                  <textarea id="provider-headers" value={form.headersText} onChange={(event) => setForm({ ...form, headersText: event.target.value })} rows={3} placeholder={'{\n  "X-Custom-Header": "value"\n}'} className="mt-1.5 w-full resize-y rounded-xl border border-[#dededb] bg-white px-3 py-2 font-mono text-xs outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]" />
                  <p className="mt-1.5 text-xs leading-5 text-[#777]">编辑已有供应商时留空会保持现有请求头；填写 <code>{}</code> 可清空。</p>
                </div>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} className="h-4 w-4 rounded border-[#bbb] text-[#171717] focus:ring-[#777]" />在模型选择器中启用此供应商</label>
              </div>}
            </div>

            <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-[#ececea] bg-[#fbfbfa] px-5 py-3 sm:px-6">
              <button type="button" onClick={closeProviderForm} disabled={busy !== null} className={secondaryButtonClass}>取消</button>
              <button type="submit" disabled={busy !== null} className={primaryButtonClass}>{busy === 'save' ? <Loader2 size={16} className="animate-spin" /> : form.providerId ? <Check size={16} /> : <Plus size={16} />}{busy === 'save' ? '保存中…' : form.providerId ? '保存更改' : '添加供应商'}</button>
            </div>
          </form>
        </dialog>
      </div>
    </dialog>
  );
}
