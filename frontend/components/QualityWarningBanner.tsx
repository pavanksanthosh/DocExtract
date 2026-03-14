'use client'

import { useState } from 'react'
import type { QualityData } from '@/lib/types'

interface QualityWarningBannerProps {
  quality: QualityData
  onReupload?: () => void
  onRetry?: () => void
  retrying?: boolean
}

export default function QualityWarningBanner({
  quality,
  onReupload,
  onRetry,
  retrying,
}: QualityWarningBannerProps) {
  const [expanded, setExpanded] = useState(false)

  const isCatastrophic = quality.short_circuited
  const hasIssues = quality.issues && quality.issues.length > 0

  if (!hasIssues && !isCatastrophic) {
    return null
  }

  const warningIssues = quality.issues?.filter((i) => i.severity === 'warning') || []

  const bgColor = isCatastrophic
    ? 'bg-red-50 border-red-200'
    : 'bg-yellow-50 border-yellow-200'
  const iconColor = isCatastrophic ? 'text-red-400' : 'text-yellow-400'
  const textColor = isCatastrophic ? 'text-red-800' : 'text-yellow-800'
  const subTextColor = isCatastrophic ? 'text-red-700' : 'text-yellow-700'

  return (
    <div className={`rounded-lg border p-4 ${bgColor}`}>
      <div className="flex items-start">
        <div className="flex-shrink-0">
          {isCatastrophic ? (
            <svg
              className={`h-5 w-5 ${iconColor}`}
              viewBox="0 0 20 20"
              fill="currentColor"
            >
              <path
                fillRule="evenodd"
                d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z"
                clipRule="evenodd"
              />
            </svg>
          ) : (
            <svg
              className={`h-5 w-5 ${iconColor}`}
              viewBox="0 0 20 20"
              fill="currentColor"
            >
              <path
                fillRule="evenodd"
                d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z"
                clipRule="evenodd"
              />
            </svg>
          )}
        </div>
        <div className="ml-3 flex-1">
          <h3 className={`text-sm font-medium ${textColor}`}>
            {isCatastrophic
              ? 'Image quality too low to process'
              : `Image quality issues detected (${quality.issues?.length || 0})`}
          </h3>
          <div className={`mt-2 text-sm ${subTextColor}`}>
            {isCatastrophic && quality.short_circuit_reason && (
              <p>{quality.short_circuit_reason}</p>
            )}
            {!isCatastrophic && warningIssues.length > 0 && (
              <p>
                OCR accuracy may be reduced. Consider re-uploading a clearer
                image for better results.
              </p>
            )}
          </div>

          {/* Expandable details */}
          {hasIssues && (
            <div className="mt-3">
              <button
                type="button"
                onClick={() => setExpanded(!expanded)}
                className={`text-sm font-medium ${textColor} hover:underline flex items-center`}
              >
                {expanded ? 'Hide details' : 'Show details'}
                <svg
                  className={`ml-1 h-4 w-4 transform transition-transform ${
                    expanded ? 'rotate-180' : ''
                  }`}
                  fill="none"
                  viewBox="0 0 24 24"
                  stroke="currentColor"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M19 9l-7 7-7-7"
                  />
                </svg>
              </button>

              {expanded && (
                <div className="mt-3 space-y-2">
                  {quality.issues?.map((issue, index) => (
                    <div
                      key={index}
                      className={`flex items-start text-sm ${
                        issue.severity === 'critical'
                          ? 'text-red-700'
                          : 'text-yellow-700'
                      }`}
                    >
                      <span className="mr-2">•</span>
                      <div>
                        <span className="font-medium capitalize">
                          {issue.type}:
                        </span>{' '}
                        {issue.message}
                        <span className="text-xs ml-2 opacity-75">
                          (value: {issue.value.toFixed(2)}, threshold:{' '}
                          {issue.threshold})
                        </span>
                        {issue.correctable && (
                          <span className="ml-2 text-xs bg-green-100 text-green-700 px-1 rounded">
                            auto-corrected
                          </span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Action buttons */}
          {(onReupload || (isCatastrophic && onRetry)) && (
            <div className="mt-4 flex gap-3">
              {isCatastrophic && onRetry && (
                <button
                  type="button"
                  onClick={onRetry}
                  disabled={retrying}
                  className="inline-flex items-center px-3 py-2 border border-gray-300 text-sm leading-4 font-medium rounded-md shadow-sm text-gray-700 bg-white hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-gray-500 disabled:opacity-50"
                >
                  {retrying ? 'Processing...' : 'Process Anyway'}
                </button>
              )}
              {onReupload && (
                <button
                  type="button"
                  onClick={onReupload}
                  className={`inline-flex items-center px-3 py-2 border border-transparent text-sm leading-4 font-medium rounded-md shadow-sm text-white ${
                    isCatastrophic
                      ? 'bg-red-600 hover:bg-red-700'
                      : 'bg-yellow-600 hover:bg-yellow-700'
                  } focus:outline-none focus:ring-2 focus:ring-offset-2 ${
                    isCatastrophic
                      ? 'focus:ring-red-500'
                      : 'focus:ring-yellow-500'
                  }`}
                >
                  <svg
                    className="-ml-0.5 mr-2 h-4 w-4"
                    fill="none"
                    viewBox="0 0 24 24"
                    stroke="currentColor"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"
                    />
                  </svg>
                  Re-upload Better Image
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
