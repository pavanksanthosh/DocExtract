'use client'

import { useEffect, useState } from 'react'
import { apiClient } from '@/lib/api-client'
import Navbar from '@/components/Navbar'
import ProtectedRoute from '@/components/ProtectedRoute'
import toast from 'react-hot-toast'

interface LLMKey {
  id: number
  provider: string
  updated_at: string
}

const LLM_PROVIDERS = [
  { value: 'openai', label: 'OpenAI', models: ['gpt-4o', 'gpt-4o-mini', 'gpt-4-turbo', 'gpt-3.5-turbo'] },
  { value: 'anthropic', label: 'Anthropic', models: ['claude-3-5-sonnet-20241022', 'claude-3-haiku-20240307'] },
  { value: 'local_slm', label: 'Local SLM (Qwen)', models: ['Qwen/Qwen2.5-3B-Instruct'] },
]

export default function AdminConfigPage() {
  const [config, setConfig] = useState<Record<string, string | number>>({})
  const [llmKeys, setLlmKeys] = useState<LLMKey[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [newKeyProvider, setNewKeyProvider] = useState('openai')
  const [newKeyValue, setNewKeyValue] = useState('')

  // Get current active provider from config
  const activeProvider = (config.llm_provider as string) || 'local_slm'
  const activeModel = (config.llm_model as string) || ''

  useEffect(() => {
    fetchData()
  }, [])

  const fetchData = async () => {
    try {
      const [configRes, keysRes] = await Promise.all([
        apiClient.getConfig(),
        apiClient.listLLMKeys()
      ])
      setConfig(configRes.data || {})
      setLlmKeys(keysRes.data || [])
    } catch (error) {
      console.error('Failed to fetch config:', error)
      toast.error('Failed to load configuration')
    } finally {
      setLoading(false)
    }
  }

  const handleProviderChange = (provider: string) => {
    const providerConfig = LLM_PROVIDERS.find(p => p.value === provider)
    setConfig({ 
      ...config, 
      llm_provider: provider,
      llm_model: providerConfig?.models[0] || ''
    })
  }

  const getAvailableModels = () => {
    const provider = LLM_PROVIDERS.find(p => p.value === activeProvider)
    return provider?.models || []
  }

  const hasKeyForProvider = (provider: string) => {
    return llmKeys.some(k => k.provider === provider)
  }

  const handleSaveConfig = async () => {
    // Validate: if cloud provider selected, must have API key
    if (activeProvider !== 'local_slm' && !hasKeyForProvider(activeProvider)) {
      toast.error(`Please add an API key for ${activeProvider} first`)
      return
    }
    
    setSaving(true)
    try {
      await apiClient.updateConfig(config)
      toast.success('Configuration saved')
    } catch (error) {
      console.error('Failed to save config:', error)
      toast.error('Failed to save configuration')
    } finally {
      setSaving(false)
    }
  }

  const handleAddKey = async () => {
    if (!newKeyValue.trim()) {
      toast.error('Please enter an API key')
      return
    }
    try {
      await apiClient.addLLMKey(newKeyValue, newKeyProvider)
      setNewKeyValue('')
      fetchData()
      toast.success('API key added')
    } catch (error) {
      console.error('Failed to add key:', error)
      toast.error('Failed to add API key')
    }
  }

  const handleDeleteKey = async (keyId: number) => {
    if (!confirm('Delete this API key?')) return
    try {
      await apiClient.deleteLLMKey(keyId)
      setLlmKeys(llmKeys.filter((k) => k.id !== keyId))
      toast.success('API key deleted')
    } catch (error) {
      console.error('Failed to delete key:', error)
      toast.error('Failed to delete API key')
    }
  }

  if (loading) {
    return (
      <ProtectedRoute adminOnly>
        <div className="min-h-screen bg-gray-50">
          <Navbar />
          <div className="flex items-center justify-center h-64">
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600"></div>
          </div>
        </div>
      </ProtectedRoute>
    )
  }

  return (
    <ProtectedRoute adminOnly>
      <div className="min-h-screen bg-gray-50">
        <Navbar />
        <main className="max-w-4xl mx-auto py-6 px-4">
          <h1 className="text-2xl font-semibold text-gray-900 mb-6">Admin Configuration</h1>

          {/* LLM Provider Selection */}
          <div className="bg-white shadow rounded-lg p-6 mb-6">
            <h2 className="text-lg font-medium text-gray-900 mb-4">LLM Provider</h2>
            <p className="text-sm text-gray-500 mb-4">
              Select which LLM to use for invoice data extraction. Local SLM runs on your server (no API key needed).
            </p>
            
            <div className="grid grid-cols-3 gap-4 mb-4">
              {LLM_PROVIDERS.map((provider) => {
                const isActive = activeProvider === provider.value
                const needsKey = provider.value !== 'local_slm'
                const hasKey = hasKeyForProvider(provider.value)
                const isDisabled = needsKey && !hasKey
                
                return (
                  <button
                    key={provider.value}
                    onClick={() => !isDisabled && handleProviderChange(provider.value)}
                    disabled={isDisabled}
                    className={`p-4 border-2 rounded-lg text-left transition-colors ${
                      isActive 
                        ? 'border-primary-600 bg-primary-50' 
                        : isDisabled
                          ? 'border-gray-200 bg-gray-50 opacity-50 cursor-not-allowed'
                          : 'border-gray-200 hover:border-gray-300'
                    }`}
                  >
                    <div className="font-medium text-gray-900">{provider.label}</div>
                    {needsKey && (
                      <div className={`text-xs mt-1 ${hasKey ? 'text-green-600' : 'text-red-500'}`}>
                        {hasKey ? '✓ API key configured' : '✗ API key required'}
                      </div>
                    )}
                    {!needsKey && (
                      <div className="text-xs mt-1 text-gray-500">No API key needed</div>
                    )}
                  </button>
                )
              })}
            </div>

            {/* Model Selection */}
            <div className="mb-4">
              <label className="block text-sm font-medium text-gray-700 mb-1">Model</label>
              <select
                value={activeModel}
                onChange={(e) => setConfig({ ...config, llm_model: e.target.value })}
                className="w-full px-3 py-2 border rounded-md"
              >
                {getAvailableModels().map((model) => (
                  <option key={model} value={model}>{model}</option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Temperature</label>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="2"
                  value={config.llm_temperature || 0.1}
                  onChange={(e) => setConfig({ ...config, llm_temperature: parseFloat(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-md"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Max Tokens</label>
                <input
                  type="number"
                  value={config.llm_max_tokens || 2000}
                  onChange={(e) => setConfig({ ...config, llm_max_tokens: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-md"
                />
              </div>
            </div>
          </div>

          {/* System Config */}
          <div className="bg-white shadow rounded-lg p-6 mb-6">
            <h2 className="text-lg font-medium text-gray-900 mb-4">System Settings</h2>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">OCR Confidence Threshold</label>
                <input
                  type="number"
                  step="0.05"
                  min="0"
                  max="1"
                  value={config.ocr_confidence_threshold || 0.7}
                  onChange={(e) => setConfig({ ...config, ocr_confidence_threshold: parseFloat(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-md"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">Validation Timeout (seconds)</label>
                <input
                  type="number"
                  value={config.validation_timeout_seconds || 30}
                  onChange={(e) => setConfig({ ...config, validation_timeout_seconds: parseInt(e.target.value) })}
                  className="w-full px-3 py-2 border rounded-md"
                />
              </div>
            </div>
            <button
              onClick={handleSaveConfig}
              disabled={saving}
              className="mt-4 px-4 py-2 bg-primary-600 text-white rounded-md hover:bg-primary-700 disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Save All Settings'}
            </button>
          </div>

          {/* LLM API Keys */}
          <div className="bg-white shadow rounded-lg p-6">
            <h2 className="text-lg font-medium text-gray-900 mb-4">LLM API Keys</h2>
            
            {/* Add Key Form */}
            <div className="flex space-x-4 mb-4">
              <select
                value={newKeyProvider}
                onChange={(e) => setNewKeyProvider(e.target.value)}
                className="px-3 py-2 border rounded-md"
              >
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
                <option value="other">Other</option>
              </select>
              <input
                type="password"
                value={newKeyValue}
                onChange={(e) => setNewKeyValue(e.target.value)}
                placeholder="API Key"
                className="flex-1 px-3 py-2 border rounded-md"
              />
              <button
                onClick={handleAddKey}
                className="px-4 py-2 bg-green-600 text-white rounded-md hover:bg-green-700"
              >
                Add Key
              </button>
            </div>

            {/* Keys List */}
            {llmKeys.length > 0 ? (
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase">Provider</th>
                    <th className="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase">Updated</th>
                    <th className="px-4 py-2 text-left text-xs font-medium text-gray-500 uppercase">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {llmKeys.map((key) => (
                    <tr key={key.id}>
                      <td className="px-4 py-2 text-sm font-medium text-gray-900">{key.provider}</td>
                      <td className="px-4 py-2 text-sm text-gray-500">{new Date(key.updated_at).toLocaleDateString()}</td>
                      <td className="px-4 py-2 text-sm">
                        <button onClick={() => handleDeleteKey(key.id)} className="text-red-600 hover:text-red-900">Delete</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="text-gray-500 text-center py-4">No API keys configured</p>
            )}
          </div>
        </main>
      </div>
    </ProtectedRoute>
  )
}
