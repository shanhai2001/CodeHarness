import { useState } from 'react';
import { X, AlertCircle } from 'lucide-react';

interface QuestionOption {
  value: string;
  label: string;
}

interface QuestionDialogProps {
  question: string;
  kind: 'single_choice' | 'multi_choice' | 'text' | 'approval';
  options?: QuestionOption[];
  onSubmit: (answer: string | string[]) => void;
  onCancel?: () => void;
}

export default function QuestionDialog({
  question,
  kind,
  options = [],
  onSubmit,
  onCancel,
}: QuestionDialogProps) {
  const [selectedSingle, setSelectedSingle] = useState<string>('');
  const [selectedMulti, setSelectedMulti] = useState<string[]>([]);
  const [textInput, setTextInput] = useState<string>('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();

    switch (kind) {
      case 'single_choice':
        if (selectedSingle) onSubmit(selectedSingle);
        break;
      case 'multi_choice':
        if (selectedMulti.length > 0) onSubmit(selectedMulti);
        break;
      case 'text':
        if (textInput.trim()) onSubmit(textInput.trim());
        break;
      case 'approval':
        // approval is handled by approve/reject buttons
        break;
    }
  };

  const handleMultiToggle = (value: string) => {
    setSelectedMulti((prev) =>
      prev.includes(value)
        ? prev.filter((v) => v !== value)
        : [...prev, value]
    );
  };

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50">
      <div className="bg-white rounded-lg shadow-xl max-w-md w-full mx-4">
        {/* Header */}
        <div className="flex items-start justify-between p-4 border-b">
          <div className="flex items-start gap-2">
            <AlertCircle className="text-blue-600 flex-shrink-0 mt-1" size={20} />
            <h3 className="text-lg font-semibold text-gray-900">User Input Required</h3>
          </div>
          {onCancel && (
            <button
              onClick={onCancel}
              className="text-gray-400 hover:text-gray-600"
            >
              <X size={20} />
            </button>
          )}
        </div>

        {/* Content */}
        <form onSubmit={handleSubmit} className="p-4 space-y-4">
          <p className="text-gray-700">{question}</p>

          {/* Single choice */}
          {kind === 'single_choice' && (
            <div className="space-y-2">
              {options.map((option) => (
                <label
                  key={option.value}
                  className="flex items-center gap-2 p-3 border rounded-lg hover:bg-gray-50 cursor-pointer"
                >
                  <input
                    type="radio"
                    name="single"
                    value={option.value}
                    checked={selectedSingle === option.value}
                    onChange={(e) => setSelectedSingle(e.target.value)}
                    className="w-4 h-4"
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </div>
          )}

          {/* Multi choice */}
          {kind === 'multi_choice' && (
            <div className="space-y-2">
              {options.map((option) => (
                <label
                  key={option.value}
                  className="flex items-center gap-2 p-3 border rounded-lg hover:bg-gray-50 cursor-pointer"
                >
                  <input
                    type="checkbox"
                    value={option.value}
                    checked={selectedMulti.includes(option.value)}
                    onChange={() => handleMultiToggle(option.value)}
                    className="w-4 h-4"
                  />
                  <span>{option.label}</span>
                </label>
              ))}
            </div>
          )}

          {/* Text input */}
          {kind === 'text' && (
            <textarea
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
              rows={4}
              placeholder="Enter your answer..."
            />
          )}

          {/* Approval */}
          {kind === 'approval' && (
            <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-3">
              <p className="text-sm text-yellow-800">
                The assistant is requesting permission to execute a command. Please review and approve or reject.
              </p>
            </div>
          )}

          {/* Actions */}
          <div className="flex gap-2 justify-end">
            {onCancel && (
              <button
                type="button"
                onClick={onCancel}
                className="px-4 py-2 border rounded-lg hover:bg-gray-50"
              >
                Cancel
              </button>
            )}
            {kind === 'approval' ? (
              <>
                <button
                  type="button"
                  onClick={() => onSubmit('reject')}
                  className="px-4 py-2 bg-red-600 text-white rounded-lg hover:bg-red-700"
                >
                  Reject
                </button>
                <button
                  type="button"
                  onClick={() => onSubmit('approve')}
                  className="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700"
                >
                  Approve
                </button>
              </>
            ) : (
              <button
                type="submit"
                className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:bg-gray-400"
                disabled={
                  (kind === 'single_choice' && !selectedSingle) ||
                  (kind === 'multi_choice' && selectedMulti.length === 0) ||
                  (kind === 'text' && !textInput.trim())
                }
              >
                Submit
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
