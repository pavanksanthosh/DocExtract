'use client'

import { useEffect, useState, type FormEvent } from 'react'
import Navbar from '@/components/Navbar'
import ProtectedRoute from '@/components/ProtectedRoute'
import { apiClient } from '@/lib/api-client'
import toast from 'react-hot-toast'

interface PATToken {
  id: number
  name: string
  token?: string
  expires_at: string
  created_at: string
  last_used_at?: string | null
}

export default function TokensPage() {
  const [tokens, setTokens] = useState<PATToken[]>([])
  const [loading, setLoading] = useState(true)
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('')
  const [expiresInDays, setExpiresInDays] = useState(90)
  const [newToken, setNewToken] = useState<PATToken | null>(null)

  useEffect(() => {
    fetchTokens()
  }, [])

  const fetchTokens = async () => {
    setLoading(true)
    try {
      const response = await apiClient.listPATs()
      setTokens(response.data || [])
    } catch (error) {
      console.error('Failed to fetch tokens:', error)
      toast.error('Failed to load tokens')
    } finally {
      setLoading(false)
    }
  }

  const handleCreateToken = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!name.trim()) {
      toast.error('Token name is required')
      return
    }

    setCreating(true)
    try {
      const token = await apiClient.createPAT(name.trim(), expiresInDays)
      setNewToken(token)
      setName('')
      setExpiresInDays(90)
      toast.success('Token created')
      await fetchTokens()
    } catch (error) {
      console.error('Failed to create token:', error)
      toast.error('Failed to create token')
    } finally {
      setCreating(false)
    }
  }

  const handleRevokeToken = async (tokenId: number) => {
    const confirmed = window.confirm('Revoke this token? This cannot be undone.')
    if (!confirmed) return

    try {
      await apiClient.revokePAT(tokenId)
      toast.success('Token revoked')
      await fetchTokens()
    } catch (error) {
      console.error('Failed to revoke token:', error)
      toast.error('Failed to revoke token')
    }
  }

  const handleCopyToken = async (token: string) => {
    try {
      await navigator.clipboard.writeText(token)
      toast.success('Token copied to clipboard')
    } catch {
      toast.error('Failed to copy token')
    }
  }

  return (
    <ProtectedRoute>
      <div className="min-h-screen bg-gray-50">
        <Navbar />
        <main className="max-w-5xl mx-auto py-6 sm:px-6 lg:px-8">
          <div className="px-4 py-6 sm:px-0">
            <h1 className="text-2xl font-semibold text-gray-900 mb-2">API Tokens</h1>
            <p className="text-gray-600 mb-6">
              Create personal access tokens for API access. Tokens are shown only once.
            </p>

            {/* Create Token */}
            <div className="bg-white shadow rounded-lg p-6 mb-6">
              <h2 className="text-lg font-semibold text-gray-900 mb-4">Create New Token</h2>
              <form className="grid grid-cols-1 md:grid-cols-3 gap-4" onSubmit={handleCreateToken}>
                <div className="md:col-span-2">
                  <label className="block text-sm font-medium text-gray-700">Token name</label>
                  <input
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. CI/CD"
                    className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-primary-500 focus:ring-primary-500 sm:text-sm"
                  />
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700">Expires in (days)</label>
                  <input
                    type="number"
                    min={1}
                    max={365}
                    value={expiresInDays}
                    onChange={(e) => setExpiresInDays(Number(e.target.value))}
                    className="mt-1 block w-full rounded-md border-gray-300 shadow-sm focus:border-primary-500 focus:ring-primary-500 sm:text-sm"
                  />
                </div>
                <div className="md:col-span-3">
                  <button
                    type="submit"
                    disabled={creating}
                    className="inline-flex items-center px-4 py-2 border border-transparent text-sm font-medium rounded-md text-white bg-primary-600 hover:bg-primary-700 disabled:opacity-50"
                  >
                    {creating ? 'Creating...' : 'Create Token'}
                  </button>
                </div>
              </form>
            </div>

            {/* New Token */}
            {newToken?.token && (
              <div className="bg-green-50 border border-green-200 rounded-lg p-6 mb-6">
                <div className="flex items-start justify-between">
                  <div>
                    <h3 className="text-sm font-semibold text-green-800">New token created</h3>
                    <p className="text-sm text-green-700 mt-1">Copy it now. You won't see it again.</p>
                  </div>
                  <button
                    onClick={() => handleCopyToken(newToken.token as string)}
                    className="text-sm font-medium text-green-800 hover:text-green-900"
                  >
                    Copy
                  </button>
                </div>
                <div className="mt-3 p-3 bg-white border border-green-200 rounded-md text-sm text-gray-800 break-all">
                  {newToken.token}
                </div>
              </div>
            )}

            {/* Tokens List */}
            <div className="bg-white shadow rounded-lg overflow-hidden">
              <div className="px-4 py-5 sm:px-6 border-b border-gray-200">
                <h3 className="text-lg leading-6 font-medium text-gray-900">Existing Tokens</h3>
              </div>
              {loading ? (
                <div className="p-8 text-center">
                  <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600 mx-auto"></div>
                </div>
              ) : tokens.length > 0 ? (
                <table className="min-w-full divide-y divide-gray-200">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Name
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Created
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Expires
                      </th>
                      <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Last Used
                      </th>
                      <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody className="bg-white divide-y divide-gray-200">
                    {tokens.map((token) => (
                      <tr key={token.id}>
                        <td className="px-6 py-4 whitespace-nowrap text-sm font-medium text-gray-900">
                          {token.name}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {new Date(token.created_at).toLocaleString()}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {token.expires_at ? new Date(token.expires_at).toLocaleDateString() : 'Never'}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                          {token.last_used_at ? new Date(token.last_used_at).toLocaleString() : 'Never'}
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-right text-sm">
                          <button
                            onClick={() => handleRevokeToken(token.id)}
                            className="text-red-600 hover:text-red-800"
                          >
                            Revoke
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <div className="p-8 text-center text-gray-500">No tokens created yet.</div>
              )}
            </div>
          </div>
        </main>
      </div>
    </ProtectedRoute>
  )
}
