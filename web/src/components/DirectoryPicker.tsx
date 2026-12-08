import { useState, useEffect, useRef, useCallback } from 'react';
import { X, ChevronLeft, RefreshCw, Folder, Home, HardDrive } from 'lucide-react';
import { backendUrl } from '../services/connection';

interface Location {
  name: string;
  path: string;
}

interface Directory {
  name: string;
  path: string;
}

interface DirectoriesResponse {
  path: string;
  parent: string | null;
  directories: Directory[];
}

interface DirectoryPickerProps {
  initialPath?: string;
  onSelect: (path: string) => void;
  onCancel: () => void;
  title?: string;
  confirmLabel?: string;
}

export default function DirectoryPicker({
  initialPath,
  onSelect,
  onCancel,
  title = '选择工作空间目录',
  confirmLabel = '选择此目录',
}: DirectoryPickerProps) {
  const [currentPath, setCurrentPath] = useState<string>('');
  const [parent, setParent] = useState<string | null>(null);
  const [directories, setDirectories] = useState<Directory[]>([]);
  const [locations, setLocations] = useState<Location[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const requestId = useRef(0);

  const navigateToPath = useCallback(async (path: string) => {
    const currentRequestId = ++requestId.current;
    setLoading(true);
    setError(null);

    try {
      const response = await fetch(
        backendUrl(`/api/filesystem/directories?path=${encodeURIComponent(path)}`)
      );

      if (!response.ok) {
        const errorData = await response.json().catch(() => null);
        throw new Error(errorData?.detail || 'Failed to load directory');
      }

      const data: DirectoriesResponse = await response.json();

      // Check if this is still the latest request
      if (currentRequestId === requestId.current) {
        setCurrentPath(data.path);
        setParent(data.parent);
        setDirectories(data.directories);
      }
    } catch (err) {
      if (currentRequestId === requestId.current) {
        setError(err instanceof Error ? err.message : 'Failed to load directory');
      }
    } finally {
      if (currentRequestId === requestId.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const loadLocations = async () => {
      try {
        const response = await fetch(backendUrl('/api/filesystem/locations'));
        if (!response.ok) throw new Error('Failed to load locations');
        const data = await response.json();
        setLocations(data.locations);
        if (initialPath) {
          await navigateToPath(initialPath);
        } else if (data.locations.length > 0) {
          await navigateToPath(data.locations[0].path);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load locations');
      }
    };

    loadLocations();
  }, [initialPath, navigateToPath]);

  const handleGoUp = () => {
    if (parent) {
      navigateToPath(parent);
    }
  };

  const handleRefresh = () => {
    if (currentPath) {
      navigateToPath(currentPath);
    }
  };

  const handleSelectDirectory = (path: string) => {
    navigateToPath(path);
  };

  const handleSelectCurrent = () => {
    if (currentPath) {
      onSelect(currentPath);
    }
  };

  const getLocationIcon = (name: string) => {
    if (name === 'Home') return <Home size={16} />;
    if (name === 'Root' || name.includes(':\\')) return <HardDrive size={16} />;
    return <Folder size={16} />;
  };

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50">
      <div className="bg-white rounded-lg shadow-xl w-[800px] h-[600px] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button
            onClick={onCancel}
            className="p-1 hover:bg-gray-100 rounded"
            aria-label="关闭"
          >
            <X size={20} />
          </button>
        </div>

        {/* Toolbar */}
        <div className="flex items-center gap-2 px-4 py-2 border-b bg-gray-50">
          <button
            onClick={handleGoUp}
            disabled={!parent || loading}
            className="p-2 hover:bg-gray-200 rounded disabled:opacity-50 disabled:cursor-not-allowed"
            aria-label="返回上一级"
          >
            <ChevronLeft size={20} />
          </button>
          <div className="flex-1 px-3 py-1.5 bg-white border rounded text-sm overflow-x-auto whitespace-nowrap">
            {currentPath || '加载中...'}
          </div>
          <button
            onClick={handleRefresh}
            disabled={loading}
            className="p-2 hover:bg-gray-200 rounded disabled:opacity-50"
            aria-label="刷新"
          >
            <RefreshCw size={20} className={loading ? 'animate-spin' : ''} />
          </button>
        </div>

        {/* Main content */}
        <div className="flex-1 flex overflow-hidden">
          {/* Sidebar - Common locations */}
          <div className="w-48 border-r bg-gray-50 overflow-y-auto">
            <div className="p-2">
              <div className="text-xs font-semibold text-gray-500 px-2 py-1">常用位置</div>
              {locations.map((location) => (
                <button
                  key={location.path}
                  onClick={() => navigateToPath(location.path)}
                  className="w-full flex items-center gap-2 px-2 py-1.5 text-sm hover:bg-gray-200 rounded text-left"
                >
                  {getLocationIcon(location.name)}
                  <span>{location.name}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Directory list */}
          <div className="flex-1 overflow-y-auto p-4">
            {error ? (
              <div className="text-center py-8 text-red-600">
                <p>{error}</p>
                <button
                  onClick={handleRefresh}
                  className="mt-2 text-sm text-blue-600 hover:underline"
                >
                  重试
                </button>
              </div>
            ) : loading ? (
              <div className="text-center py-8 text-gray-500">加载中...</div>
            ) : directories.length === 0 ? (
              <div className="text-center py-8 text-gray-500">此目录为空</div>
            ) : (
              <div className="grid grid-cols-1 gap-1">
                {directories.map((dir) => (
                  <button
                    key={dir.path}
                    onClick={() => handleSelectDirectory(dir.path)}
                    className="flex items-center gap-2 px-3 py-2 hover:bg-gray-100 rounded text-left"
                  >
                    <Folder size={18} className="text-blue-500 flex-shrink-0" />
                    <span className="truncate">{dir.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between px-4 py-3 border-t bg-gray-50">
          <div className="flex-1 text-sm text-gray-600 truncate mr-4">
            当前选择: {currentPath}
          </div>
          <div className="flex gap-2">
            <button
              onClick={onCancel}
              className="px-4 py-2 text-sm border rounded hover:bg-gray-100"
            >
              取消
            </button>
            <button
              onClick={handleSelectCurrent}
              disabled={!currentPath}
              className="px-4 py-2 text-sm bg-blue-600 text-white rounded hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {confirmLabel}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
