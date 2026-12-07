import { ArrowLeft, ExternalLink, Loader2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

interface ObservabilityPanelProps {
  url: string;
  onClose: () => void;
}

export default function ObservabilityPanel({ url, onClose }: ObservabilityPanelProps) {
  const [loading, setLoading] = useState(true);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeButtonRef.current?.focus();
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [onClose]);

  return (
    <section
      role="dialog"
      aria-modal="true"
      aria-label="Agent 监控"
      className="fixed inset-0 z-50 flex flex-col bg-[#fcfcfc]"
    >
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-[#ececec] bg-[#f9f9f9] px-3">
        <button
          ref={closeButtonRef}
          type="button"
          onClick={onClose}
          aria-label="返回 CodeHarness"
          className="flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm text-[#555] transition-colors hover:bg-[#ececec] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]"
        >
          <ArrowLeft size={17} />
          返回
        </button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-semibold">Agent 监控</h2>
        </div>
        <a
          href={url}
          target="_blank"
          rel="noreferrer"
          aria-label="在新窗口打开 Agent 监控"
          className="flex h-9 items-center gap-2 rounded-lg px-2.5 text-sm text-[#666] transition-colors hover:bg-[#ececec] hover:text-[#171717] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#777]"
        >
          <ExternalLink size={16} />
          <span className="hidden sm:inline">新窗口打开</span>
        </a>
      </header>
      <div className="relative min-h-0 flex-1 bg-white">
        {loading && (
          <div className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-white text-sm text-[#777]">
            <Loader2 size={18} className="animate-spin" />
            正在加载监控页面
          </div>
        )}
        <iframe
          src={url}
          title="MLflow Agent 监控"
          className="h-full w-full border-0"
          onLoad={() => setLoading(false)}
        />
      </div>
    </section>
  );
}
