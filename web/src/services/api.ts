import { ModelOptions } from '../types';

export async function getModelOptions(): Promise<ModelOptions> {
  const response = await fetch('/api/model-options');
  if (!response.ok) {
    throw new Error('Failed to fetch model options');
  }
  return response.json();
}
