import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronLeft,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Server,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Star,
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
  refreshConfiguredModel,
  updateConfiguredModel,
  updateProvider,
} from '../services/api';
import type {
  ConfiguredModel,
  ProviderConfiguration,
  ProviderMutation,
  ProviderPreset,
} from '../types';

type View = 'detail' | 'catalog' | 'form';
type Section = 'general' | 'providers';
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

export default function SettingsDialog({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ['provider-settings'], queryFn: getProviderSettings });
  const [section, setSection] = useState<Section>('general');
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [view, setView] = useState<View>('detail');
  const [form, setForm] = useState<ProviderForm>(() => emptyForm());
  const [catalogSearch, setCatalogSearch] = useState('');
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
  const catalog = presets.filter((preset) => {
    const query = catalogSearch.trim().toLocaleLowerCase();
    return !query || `${preset.name} ${preset.description} ${preset.base_url}`.toLocaleLowerCase().includes(query);
  });
  const visibleModels = useMemo(() => {
    if (!selectedProvider) return [];
    const query = modelSearch.trim().toLocaleLowerCase();
    return selectedProvider.models.filter((model) => !query || `${model.display_name} ${model.model_id}`.toLocaleLowerCase().includes(query));
  }, [selectedProvider, modelSearch]);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  useEffect(() => {
    if (selectedProviderId && providers.some((provider) => provider.id === selectedProviderId)) return;
    if (providers.length) setSelectedProviderId(providers[0].id);
  }, [providers, selectedProviderId]);

  const refreshQueries = async () => {
    await queryClient.invalidateQueries({ queryKey: ['provider-settings'] });
    await queryClient.invalidateQueries({ queryKey: ['model-options'] });
  };

  const openCatalog = () => {
    setSection('providers');
    setNotice(null);
    setCatalogSearch('');
    setView('catalog');
  };

  const openCreateForm = (preset?: ProviderPreset) => {
    setForm(emptyForm(preset));
    setShowKey(false);
    setAdvancedOpen(!preset);
    setNotice(null);
    setView('form');
  };

  const openEditForm = (provider: ProviderConfiguration) => {
    setForm(fromProvider(provider));
    setShowKey(false);
    setAdvancedOpen(false);
    setNotice(null);
    setView('form');
  };

  const selectProvider = (providerId: string) => {
    setSelectedProviderId(providerId);
    setView('detail');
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
    let saved: ProviderConfiguration | null = null;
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
      setSelectedProviderId(saved.id);
      await refreshQueries();
      setBusy('discover');
      try {
        const result = await discoverProviderModels(saved.id);
        await refreshQueries();
        setNotice({ kind: 'success', text: result.message });
      } catch (error) {
        setNotice({ kind: 'error', text: `供应商已保存，但获取模型失败：${errorText(error)}` });
      }
      setView('detail');
    } catch (error) {
      if (saved) setSelectedProviderId(saved.id);
      await refreshQueries();
      setNotice({ kind: 'error', text: errorText(error) });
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
      const remaining = providers.filter((provider) => provider.id !== selectedProvider.id);
      setSelectedProviderId(remaining[0]?.id || null);
      setView('detail');
      setNotice({ kind: 'success', text: '供应商已删除' });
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
      onClose={onClose}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
      className="m-auto h-[min(86vh,760px)] w-[min(94vw,980px)] max-w-none overflow-hidden rounded-[26px] border border-[#dfdfdc] bg-white p-0 text-[#171717] shadow-[0_28px_100px_rgba(0,0,0,0.24)] backdrop:bg-black/35"
    >
      <div className="flex h-full min-h-0 flex-col sm:flex-row">
        <aside className="flex shrink-0 flex-col border-b border-[#ececea] bg-[#f7f7f5] sm:w-[252px] sm:border-b-0 sm:border-r">
          <div className="flex items-center justify-between px-4 pb-3 pt-4 sm:pb-4">
            <div className="flex items-center gap-2.5"><Settings2 size={18} aria-hidden="true" /><h2 id="settings-title" className="text-[15px] font-semibold">设置</h2></div>
            <button type="button" onClick={onClose} aria-label="关闭设置" className="rounded-lg p-2 text-[#777] hover:bg-[#eaeae6] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#666]"><X size={17} /></button>
          </div>
          <nav aria-label="设置分类" className="flex gap-1.5 overflow-x-auto px-3 pb-3 sm:block sm:space-y-1 sm:overflow-visible">
            <button type="button" onClick={() => { setSection('general'); setNotice(null); }} aria-current={section === 'general' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'general' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <SlidersHorizontal size={16} aria-hidden="true" />
              <span>通用</span>
            </button>
            <button type="button" onClick={() => { setSection('providers'); setNotice(null); }} aria-current={section === 'providers' ? 'page' : undefined} className={`flex min-w-[132px] items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${section === 'providers' ? 'bg-[#202020] text-white shadow-sm' : 'text-[#555] hover:bg-[#ededE9]'}`}>
              <Server size={16} aria-hidden="true" />
              <span>模型供应商</span>
            </button>
          </nav>
          {section === 'providers' && (
            <div className="flex min-h-0 flex-1 flex-col border-t border-[#e5e5e1] px-3 pt-3">
              <p className="px-2 pb-2 text-xs font-medium text-[#777]">供应商</p>
              <div className="flex gap-2 overflow-x-auto pb-2 sm:block sm:min-h-0 sm:flex-1 sm:space-y-1 sm:overflow-y-auto sm:overscroll-contain">
                {providers.map((provider) => (
                  <button
                    key={provider.id}
                    type="button"
                    onClick={() => selectProvider(provider.id)}
                    className={`flex min-w-[180px] items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777] sm:min-w-0 sm:w-full ${selectedProviderId === provider.id && view !== 'catalog' && view !== 'form' ? 'bg-white shadow-sm' : 'hover:bg-[#ededE9]'}`}
                  >
                    <ProviderMark name={provider.name} size="sm" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{provider.name}</span>
                      <span className="block text-[11px] text-[#8a8a86]">{provider.models.filter((model) => model.enabled).length} 个可用模型</span>
                    </span>
                    {provider.credential_configured && <KeyRound size={13} className="shrink-0 text-[#65836e]" aria-label="已配置凭据" />}
                  </button>
                ))}
                {!settings.isLoading && !providers.length && <p className="rounded-xl bg-white/70 px-3 py-3 text-xs leading-5 text-[#777]">尚未添加供应商。</p>}
              </div>
              <div className="py-3">
                <button type="button" onClick={openCatalog} className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#dededb] bg-white px-3 py-2.5 text-sm font-medium hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><Plus size={16} />添加供应商</button>
              </div>
            </div>
          )}
        </aside>

        <main className="min-h-0 min-w-0 flex-1 overflow-y-auto">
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
                <div className="mt-6 rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] px-6 py-10 text-center sm:px-10 sm:py-14">
                  <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#f0f0ed] text-[#666]"><SlidersHorizontal size={22} aria-hidden="true" /></span>
                  <h4 className="mt-4 text-base font-semibold">通用设置尚未提供</h4>
                  <p className="mx-auto mt-1.5 max-w-sm text-sm leading-6 text-[#777]">这里会放置界面、会话或其他应用级配置。模型供应商已作为独立分类管理。</p>
                  <button type="button" onClick={() => setSection('providers')} className={`${secondaryButtonClass} mt-5`}><Server size={15} />前往模型供应商</button>
                </div>
              </section>
            ) : settings.isError ? (
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <AlertCircle size={28} className="text-[#9c4b42]" aria-hidden="true" />
                <h3 className="mt-3 text-base font-semibold">无法加载供应商设置</h3>
                <p className="mt-1 text-sm text-[#777]">{errorText(settings.error)}</p>
                <button type="button" onClick={() => void settings.refetch()} className={`${secondaryButtonClass} mt-4`}><RefreshCw size={15} />重试</button>
              </div>
            ) : settings.isLoading ? (
              <div className="flex flex-1 items-center justify-center gap-2 text-sm text-[#777]"><Loader2 size={18} className="animate-spin" aria-hidden="true" />正在加载设置…</div>
            ) : view === 'catalog' ? (
              <section aria-labelledby="provider-catalog-title">
                <div className="flex items-start gap-3">
                  <button type="button" onClick={() => setView('detail')} aria-label="返回供应商设置" className="mt-0.5 rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><ChevronLeft size={18} /></button>
                  <div><h3 id="provider-catalog-title" className="text-xl font-semibold tracking-tight">选择模型供应商</h3><p className="mt-1 text-sm leading-6 text-[#777]">已知供应商会自动填写地址和协议；也可以添加自定义 OpenAI 兼容服务。</p></div>
                </div>
                <label htmlFor="provider-catalog-search" className="sr-only">搜索供应商</label>
                <div className="relative mt-5"><Search size={17} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#888]" aria-hidden="true" /><input id="provider-catalog-search" autoFocus value={catalogSearch} onChange={(event) => setCatalogSearch(event.target.value)} placeholder="搜索供应商" className="h-11 w-full rounded-2xl border border-[#dededb] bg-white pl-10 pr-3 text-sm outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]" /></div>
                <div className="mt-4 grid gap-2 sm:grid-cols-2">
                  {catalog.map((preset) => (
                    <button key={preset.id} type="button" onClick={() => openCreateForm(preset)} className="flex items-start gap-3 rounded-2xl border border-[#e6e6e2] bg-white p-3.5 text-left transition hover:border-[#cfcfca] hover:bg-[#fbfbfa] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">
                      <ProviderMark name={preset.name} />
                      <span className="min-w-0"><span className="block text-sm font-semibold">{preset.name}</span><span className="mt-0.5 block text-xs leading-5 text-[#777]">{preset.description}</span></span>
                    </button>
                  ))}
                  <button type="button" onClick={() => openCreateForm()} className="flex items-start gap-3 rounded-2xl border border-dashed border-[#cacac5] bg-[#fafaf8] p-3.5 text-left transition hover:border-[#999992] hover:bg-[#f4f4f1] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#e9e9e5]"><Plus size={18} aria-hidden="true" /></span>
                    <span><span className="block text-sm font-semibold">自定义供应商</span><span className="mt-0.5 block text-xs leading-5 text-[#777]">输入 OpenAI Chat Completions 兼容地址</span></span>
                  </button>
                </div>
                {!catalog.length && <p className="mt-8 text-center text-sm text-[#777]">没有匹配的供应商预设</p>}
              </section>
            ) : view === 'form' ? (
              <section aria-labelledby="provider-form-title">
                <div className="flex items-start gap-3">
                  <button type="button" onClick={() => setView(form.providerId ? 'detail' : 'catalog')} aria-label="返回" className="mt-0.5 rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><ChevronLeft size={18} /></button>
                  <div className="min-w-0 flex-1"><h3 id="provider-form-title" className="text-xl font-semibold tracking-tight">{form.providerId ? '编辑供应商' : `添加 ${form.name || '自定义供应商'}`}</h3><p className="mt-1 text-sm leading-6 text-[#777]">凭据只保存在本机后端，不会写入普通配置响应，也不会发送给 Models.dev。</p></div>
                </div>
                <form onSubmit={submitProvider} className="mt-6 space-y-4">
                  <div>
                    <label htmlFor="provider-name" className="text-sm font-medium">名称</label>
                    <input id="provider-name" autoFocus value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} maxLength={100} placeholder="例如：公司模型网关" className={inputClass} />
                  </div>
                  {form.authType === 'bearer' && (
                    <div>
                      <label htmlFor="provider-api-key" className="text-sm font-medium">API Key</label>
                      <div className="relative">
                        <input id="provider-api-key" type={showKey ? 'text' : 'password'} value={form.apiKey} onChange={(event) => setForm({ ...form, apiKey: event.target.value })} autoComplete="new-password" placeholder={form.credentialConfigured ? '已保存，留空保持不变' : '输入 API Key'} className={`${inputClass} pr-11`} />
                        <button type="button" onClick={() => setShowKey((value) => !value)} aria-label={showKey ? '隐藏 API Key' : '显示 API Key'} className="absolute right-1 top-[11px] rounded-lg p-2 text-[#777] hover:bg-[#f2f2ef] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]">{showKey ? <EyeOff size={16} /> : <Eye size={16} />}</button>
                      </div>
                      <p className="mt-1.5 text-xs leading-5 text-[#777]">会使用 Bearer Authorization 请求头。</p>
                    </div>
                  )}
                  <button type="button" onClick={(event) => { event.preventDefault(); setAdvancedOpen((value) => !value); }} aria-expanded={advancedOpen} className="flex items-center gap-2 rounded-lg py-1 text-sm font-medium text-[#555] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><ChevronDown size={16} className={`transition-transform ${advancedOpen ? 'rotate-180' : ''}`} />高级配置</button>
                  {advancedOpen && <div className="space-y-4 rounded-2xl border border-[#e6e6e2] bg-[#fbfbfa] p-4">
                    <div><label htmlFor="provider-base-url" className="text-sm font-medium">API 地址</label><input id="provider-base-url" value={form.baseUrl} onChange={(event) => setForm({ ...form, baseUrl: event.target.value })} placeholder="https://api.example.com/v1" className={inputClass} /><p className="mt-1.5 text-xs text-[#777]">保留上游要求的路径前缀，系统只追加 <code>/models</code>。</p></div>
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div><label htmlFor="provider-auth" className="text-sm font-medium">认证方式</label><select id="provider-auth" value={form.authType} onChange={(event) => setForm({ ...form, authType: event.target.value as 'bearer' | 'none' })} className={inputClass}><option value="bearer">Bearer API Key</option><option value="none">无需认证</option></select></div>
                      <div><label htmlFor="models-dev-provider" className="text-sm font-medium">Models.dev 供应商 ID</label><input id="models-dev-provider" value={form.metadataProviderId} onChange={(event) => setForm({ ...form, metadataProviderId: event.target.value })} placeholder="例如 deepseek" className={inputClass} /><p className="mt-1.5 text-xs text-[#777]">可选，只用模型 ID 查询元数据。</p></div>
                    </div>
                    <div><label htmlFor="provider-headers" className="text-sm font-medium">额外请求头</label><textarea id="provider-headers" value={form.headersText} onChange={(event) => setForm({ ...form, headersText: event.target.value })} rows={3} placeholder={'{\n  "X-Custom-Header": "value"\n}'} className="mt-1.5 w-full resize-y rounded-xl border border-[#dededb] bg-white px-3 py-2 font-mono text-xs outline-none focus:border-[#8b8b88] focus:ring-2 focus:ring-[#dcdcd8]" /><p className="mt-1.5 text-xs text-[#777]">编辑已有供应商时留空会保持现有请求头；填写 <code>{}</code> 可清空。</p></div>
                    <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(event) => setForm({ ...form, enabled: event.target.checked })} className="h-4 w-4 rounded border-[#bbb] text-[#171717] focus:ring-[#777]" />在模型选择器中启用此供应商</label>
                  </div>}
                  <div className="flex flex-wrap items-center gap-2 pt-2">
                    <button type="submit" disabled={busy !== null} className={primaryButtonClass}>{busy === 'save' || busy === 'discover' ? <Loader2 size={16} className="animate-spin" /> : <Server size={16} />}{busy === 'discover' ? '正在获取模型…' : '保存并获取模型'}</button>
                    <button type="button" onClick={() => setView(form.providerId ? 'detail' : 'catalog')} disabled={busy !== null} className={secondaryButtonClass}>取消</button>
                  </div>
                </form>
              </section>
            ) : selectedProvider ? (
              <section aria-labelledby="provider-detail-title">
                <div className="flex flex-wrap items-start gap-3">
                  <ProviderMark name={selectedProvider.name} />
                  <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h3 id="provider-detail-title" className="truncate text-xl font-semibold tracking-tight">{selectedProvider.name}</h3><span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${selectedProvider.enabled ? 'bg-[#edf6ef] text-[#396447]' : 'bg-[#f0f0ed] text-[#777]'}`}>{selectedProvider.enabled ? '已启用' : '已停用'}</span></div><p className="mt-1 break-all text-xs text-[#777]">{selectedProvider.base_url}</p><div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-[#777]"><span className="inline-flex items-center gap-1"><KeyRound size={13} />{selectedProvider.auth_type === 'none' ? '无需认证' : selectedProvider.credential_configured ? '凭据已保存' : '缺少凭据'}</span><span className="inline-flex items-center gap-1"><ShieldCheck size={13} />只读模型发现</span></div></div>
                  <div className="flex items-center gap-1">
                    <button type="button" onClick={() => openEditForm(selectedProvider)} aria-label="编辑供应商" title="编辑供应商" className="rounded-lg p-2 text-[#777] hover:bg-[#f1f1ee] focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#777]"><Pencil size={16} /></button>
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
              <div className="flex flex-1 flex-col items-center justify-center text-center">
                <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#f1f1ee]"><Server size={25} className="text-[#666]" aria-hidden="true" /></span>
                <h3 className="mt-4 text-lg font-semibold">添加一个模型供应商</h3>
                <p className="mt-1 max-w-sm text-sm leading-6 text-[#777]">选择 OpenAI、百炼、DeepSeek 等预设，或接入自己的 OpenAI 兼容服务。</p>
                <button type="button" onClick={openCatalog} className={`${primaryButtonClass} mt-5`}><Plus size={16} />添加供应商</button>
              </div>
            )}
          </div>
        </main>
      </div>
    </dialog>
  );
}
