'use client'

import React, { useEffect, useState } from 'react'
import { useParams } from 'next/navigation'
import { apiClient } from '@/lib/api-client'
import Navbar from '@/components/Navbar'
import ProtectedRoute from '@/components/ProtectedRoute'
import OCRDebugPanel from '@/components/OCRDebugPanel'
import Link from 'next/link'

interface LineItem {
  description: string
  quantity: number
  unit_price: number
  total: number
}

interface InvoiceResult {
  invoice_number: string
  date: string
  vendor: string
  total: number
  currency: string
  confidence: number
  line_items: LineItem[]
  validation_errors?: string[]
}

interface JobData {
  job_id: string
  filename: string
  status: string
  error_message?: string
  created_at: string
  completed_at?: string
  result?: InvoiceResult
}

const formatProcessingTime = (createdAt: string, completedAt?: string): string => {
  if (!completedAt) return '-'
  const start = new Date(createdAt).getTime()
  const end = new Date(completedAt).getTime()
  const diffMs = end - start
  
  if (diffMs < 1000) return `${diffMs}ms`
  if (diffMs < 60000) return `${(diffMs / 1000).toFixed(1)}s`
  const minutes = Math.floor(diffMs / 60000)
  const seconds = ((diffMs % 60000) / 1000).toFixed(0)
  return `${minutes}m ${seconds}s`
}

export default function InvoiceViewerPage() {
  const params = useParams()
  const jobId = params.jobId as string
  const [job, setJob] = useState<JobData | null>(null)
  const [loading, setLoading] = useState(true)
  const [polling, setPolling] = useState(false)

  useEffect(() => {
    fetchJob()
  }, [jobId])

  useEffect(() => {
    // Poll for updates if job is still processing
    if (job && ['pending', 'processing', 'ocr_complete', 'llm_complete'].includes(job.status)) {
      setPolling(true)
      const interval = setInterval(fetchJob, 3000)
      return () => clearInterval(interval)
    } else {
      setPolling(false)
    }
  }, [job?.status])

  const fetchJob = async () => {
    try {
      const response = await apiClient.getJob(jobId)
      setJob(response.data)
    } catch (error) {
      console.error('Failed to fetch job:', error)
    } finally {
      setLoading(false)
    }
  }

  const getStatusBadge = (status: string) => {
    const colors: Record<string, string> = {
      pending: 'bg-yellow-100 text-yellow-800',
      processing: 'bg-blue-100 text-blue-800',
      ocr_complete: 'bg-blue-100 text-blue-800',
      llm_complete: 'bg-blue-100 text-blue-800',
      completed: 'bg-green-100 text-green-800',
      failed: 'bg-red-100 text-red-800',
    }
    return colors[status] || 'bg-gray-100 text-gray-800'
  }

  return (
    <ProtectedRoute>
      <div className="min-h-screen bg-gray-50">
        <Navbar />
        <main className="max-w-7xl mx-auto py-6 sm:px-6 lg:px-8">
          <div className="px-4 py-6 sm:px-0">
            <div className="mb-6">
              <Link href="/invoices" className="text-primary-600 hover:text-primary-800 text-sm">
                ← Back to Invoices
              </Link>
            </div>

            {loading ? (
              <div className="bg-white shadow rounded-lg p-8 text-center">
                <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-primary-600 mx-auto"></div>
                <p className="mt-4 text-gray-500">Loading invoice...</p>
              </div>
            ) : job ? (
              <div className="space-y-6">
                {/* Header */}
                <div className="bg-white shadow rounded-lg p-6">
                  <div className="flex justify-between items-start">
                    <div>
                      <h1 className="text-2xl font-semibold text-gray-900">{job.filename}</h1>
                      <p className="text-sm text-gray-500 mt-1">Job ID: {job.job_id}</p>
                    </div>
                    <div className="flex items-center space-x-2">
                      {polling && (
                        <div className="animate-spin rounded-full h-4 w-4 border-b-2 border-primary-600"></div>
                      )}
                      <span className={`px-3 py-1 text-sm font-semibold rounded-full ${getStatusBadge(job.status)}`}>
                        {job.status}
                      </span>
                    </div>
                  </div>

                  <div className="mt-4 grid grid-cols-2 md:grid-cols-3 gap-4 text-sm">
                    <div>
                      <span className="text-gray-500">Created:</span>{' '}
                      <span className="text-gray-900">{new Date(job.created_at).toLocaleString()}</span>
                    </div>
                    {job.completed_at && (
                      <div>
                        <span className="text-gray-500">Completed:</span>{' '}
                        <span className="text-gray-900">{new Date(job.completed_at).toLocaleString()}</span>
                      </div>
                    )}
                    {job.completed_at && (
                      <div>
                        <span className="text-gray-500">Processing Time:</span>{' '}
                        <span className="text-gray-900 font-medium">{formatProcessingTime(job.created_at, job.completed_at)}</span>
                      </div>
                    )}
                  </div>

                  {job.error_message && (
                    <div className="mt-4 p-4 bg-red-50 border border-red-200 rounded-md">
                      <h3 className="text-sm font-medium text-red-800 mb-2">Validation Errors</h3>
                      {job.result?.validation_errors ? (
                        <ul className="list-disc list-inside space-y-1">
                          {job.result.validation_errors.map((error: string, index: number) => (
                            <li key={index} className="text-sm text-red-700">{error}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="text-sm text-red-800">{job.error_message}</p>
                      )}
                    </div>
                  )}
                </div>

                {/* Extraction Results */}
                {job.result && (
                  <div className={`bg-white shadow rounded-lg p-6 ${job.status === 'failed' ? 'border-l-4 border-red-400' : ''}`}>
                    <div className="flex justify-between items-center mb-4">
                      <h2 className="text-lg font-semibold text-gray-900">Extracted Data (JSON)</h2>
                      {job.status === 'failed' && (
                        <span className="text-sm text-red-600 bg-red-50 px-2 py-1 rounded">Validation Failed</span>
                      )}
                    </div>
                    
                    <div className="bg-gray-900 rounded-lg p-4 overflow-x-auto">
                      <pre className="text-sm text-green-400 font-mono whitespace-pre-wrap">
                        {JSON.stringify(job.result, null, 2)}
                      </pre>
                    </div>
                  </div>
                )}

                {/* Processing Status */}
                {['pending', 'processing', 'ocr_complete', 'llm_complete'].includes(job.status) && (
                  <div className="bg-blue-50 border border-blue-200 rounded-lg p-6 text-center">
                    <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-blue-600 mx-auto"></div>
                    <p className="mt-4 text-blue-800">Processing your invoice... This may take a few moments.</p>
                    <p className="text-sm text-blue-600 mt-2">Current status: {job.status}</p>
                  </div>
                )}

                {/* Debug Panel (Admin Only) */}
                <div className="bg-white shadow rounded-lg p-6">
                  <OCRDebugPanel jobId={job.job_id} />
                </div>
              </div>
            ) : (
              <div className="bg-white shadow rounded-lg p-8 text-center">
                <p className="text-gray-500">Invoice not found</p>
              </div>
            )}
          </div>
        </main>
      </div>
    </ProtectedRoute>
  )
}
