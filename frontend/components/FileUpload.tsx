'use client'

import { useCallback, useState } from 'react'
import { useDropzone } from 'react-dropzone'
import { apiClient } from '@/lib/api-client'
import toast from 'react-hot-toast'

interface FileUploadProps {
  onUploadComplete?: (jobIds: string[]) => void
}

export default function FileUpload({ onUploadComplete }: FileUploadProps) {
  const [uploading, setUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<Record<string, number>>({})

  const onDrop = useCallback(async (acceptedFiles: File[]) => {
    if (acceptedFiles.length === 0) return

    setUploading(true)
    const jobIds: string[] = []

    try {
      if (acceptedFiles.length === 1) {
        // Single file upload
        const file = acceptedFiles[0]
        setUploadProgress({ [file.name]: 0 })
        
        const response = await apiClient.uploadInvoice(file)
        jobIds.push(response.data.job_id)
        setUploadProgress({ [file.name]: 100 })
        toast.success(`Uploaded ${file.name}`)
      } else {
        // Bulk upload
        const progress: Record<string, number> = {}
        acceptedFiles.forEach(f => progress[f.name] = 0)
        setUploadProgress(progress)

        const response = await apiClient.uploadInvoicesBulk(acceptedFiles)
        response.data.jobs.forEach((job: { job_id: string }) => jobIds.push(job.job_id))
        
        acceptedFiles.forEach(f => progress[f.name] = 100)
        setUploadProgress(progress)
        toast.success(`Uploaded ${acceptedFiles.length} files`)
      }

      onUploadComplete?.(jobIds)
    } catch (error) {
      console.error('Upload failed:', error)
      toast.error('Upload failed. Please try again.')
    } finally {
      setUploading(false)
      setTimeout(() => setUploadProgress({}), 2000)
    }
  }, [onUploadComplete])

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      'application/pdf': ['.pdf'],
      'image/png': ['.png'],
      'image/jpeg': ['.jpg', '.jpeg'],
    },
    maxSize: 10 * 1024 * 1024, // 10MB
    disabled: uploading,
  })

  return (
    <div className="w-full">
      <div
        {...getRootProps()}
        className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors
          ${isDragActive ? 'border-primary-500 bg-primary-50' : 'border-gray-300 hover:border-primary-400'}
          ${uploading ? 'opacity-50 cursor-not-allowed' : ''}`}
      >
        <input {...getInputProps()} />
        <div className="space-y-2">
          <svg
            className="mx-auto h-12 w-12 text-gray-400"
            stroke="currentColor"
            fill="none"
            viewBox="0 0 48 48"
          >
            <path
              d="M28 8H12a4 4 0 00-4 4v20m32-12v8m0 0v8a4 4 0 01-4 4H12a4 4 0 01-4-4v-4m32-4l-3.172-3.172a4 4 0 00-5.656 0L28 28M8 32l9.172-9.172a4 4 0 015.656 0L28 28m0 0l4 4m4-24h8m-4-4v8m-12 4h.02"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          {isDragActive ? (
            <p className="text-primary-600">Drop the files here...</p>
          ) : (
            <>
              <p className="text-gray-600">
                <span className="font-medium text-primary-600">Click to upload</span> or drag and drop
              </p>
              <p className="text-sm text-gray-500">PDF, PNG, JPG up to 10MB</p>
            </>
          )}
        </div>
      </div>

      {/* Upload Progress */}
      {Object.keys(uploadProgress).length > 0 && (
        <div className="mt-4 space-y-2">
          {Object.entries(uploadProgress).map(([filename, progress]) => (
            <div key={filename} className="flex items-center space-x-3">
              <div className="flex-1">
                <div className="flex justify-between text-sm">
                  <span className="text-gray-700 truncate">{filename}</span>
                  <span className="text-gray-500">{progress}%</span>
                </div>
                <div className="mt-1 w-full bg-gray-200 rounded-full h-2">
                  <div
                    className="bg-primary-600 h-2 rounded-full transition-all duration-300"
                    style={{ width: `${progress}%` }}
                  />
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
