'use client'

import { useRouter } from 'next/navigation'
import Navbar from '@/components/Navbar'
import ProtectedRoute from '@/components/ProtectedRoute'
import FileUpload from '@/components/FileUpload'
import toast from 'react-hot-toast'

export default function UploadPage() {
  const router = useRouter()

  const handleUploadComplete = (jobIds: string[]) => {
    if (jobIds.length === 1) {
      toast.success('Invoice uploaded! Redirecting to view...')
      setTimeout(() => router.push(`/invoices/${jobIds[0]}`), 1500)
    } else {
      toast.success(`${jobIds.length} invoices uploaded!`)
      setTimeout(() => router.push('/invoices'), 1500)
    }
  }

  return (
    <ProtectedRoute>
      <div className="min-h-screen bg-gray-50">
        <Navbar />
        <main className="max-w-3xl mx-auto py-6 sm:px-6 lg:px-8">
          <div className="px-4 py-6 sm:px-0">
            <h1 className="text-2xl font-semibold text-gray-900 mb-2">Upload Invoice</h1>
            <p className="text-gray-600 mb-6">
              Upload PDF or image files to extract invoice data. You can upload multiple files at once.
            </p>

            <div className="bg-white shadow rounded-lg p-6">
              <FileUpload onUploadComplete={handleUploadComplete} />
            </div>

            <div className="mt-6 bg-blue-50 border border-blue-200 rounded-lg p-4">
              <h3 className="text-sm font-medium text-blue-800">Supported formats</h3>
              <ul className="mt-2 text-sm text-blue-700 list-disc list-inside">
                <li>PDF documents</li>
                <li>PNG images</li>
                <li>JPEG/JPG images</li>
              </ul>
              <p className="mt-2 text-sm text-blue-700">Maximum file size: 10MB per file</p>
            </div>
          </div>
        </main>
      </div>
    </ProtectedRoute>
  )
}
