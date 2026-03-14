'use client'

import { useState } from 'react'
import { useAuth } from '@/lib/auth-context'
import { apiClient } from '@/lib/api-client'

interface DebugStages {
  raw_ocr_result: any
  text_blocks: any
  layout_result: any
  anchor_results: any
  table_results: any
  preprocessing_metadata: any
  image_quality_metrics: any
  structure_quality_score: any
  validation_results: any
  structured_text: string | null
  llm_prompt: string | null
  llm_raw_response: string | null
  llm_parsed_result: any
  llm_merged_result: any
}

interface DebugData {
  job_id: string
  created_at: string | null
  stages: DebugStages
}

interface OCRDebugPanelProps {
  jobId: string
}

const STAGE_LABELS: Record<string, string> = {
  raw_ocr_result: 'Raw PaddleOCR Output',
  text_blocks: 'Text Blocks',
  layout_result: 'Layout Analysis',
  anchor_results: 'Anchor Extractions',
  table_results: 'Table Parsing',
  preprocessing_metadata: 'Preprocessing',
  image_quality_metrics: 'Image Quality',
  structure_quality_score: 'Structure Score',
  validation_results: 'Validation Results',
  structured_text: 'Structured Text',
  llm_prompt: 'LLM Prompt',
  llm_raw_response: 'LLM Raw Response',
  llm_parsed_result: 'LLM Parsed Result',
  llm_merged_result: 'LLM Merged Result'
}

function QualityIndicator({ value, threshold, inverse = false }: { value: number, threshold: number, inverse?: boolean }) {
  const isGood = inverse ? value < threshold : value >= threshold
  const color = isGood ? 'bg-green-500' : 'bg-red-500'
  return (
    <span className={`inline-block w-3 h-3 rounded-full ${color} mr-2`} title={isGood ? 'Good' : 'Below threshold'} />
  )
}

function ValidationBadge({ passed }: { passed: boolean }) {
  return (
    <span className={`px-2 py-1 text-xs font-medium rounded ${passed ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800'}`}>
      {passed ? 'PASSED' : 'FAILED'}
    </span>
  )
}

function CollapsibleSection({ title, children, defaultOpen = false }: { title: string, children: React.ReactNode, defaultOpen?: boolean }) {
  const [isOpen, setIsOpen] = useState(defaultOpen)
  
  return (
    <div className="border rounded-lg mb-2">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full px-4 py-3 text-left font-medium bg-gray-50 hover:bg-gray-100 flex justify-between items-center"
      >
        <span>{title}</span>
        <span className="text-gray-500">{isOpen ? '▼' : '▶'}</span>
      </button>
      {isOpen && (
        <div className="p-4 bg-white">
          {children}
        </div>
      )}
    </div>
  )
}

function JsonViewer({ data }: { data: any }) {
  if (data === null || data === undefined) {
    return <span className="text-gray-400 italic">No data</span>
  }
  
  return (
    <pre className="bg-gray-900 text-green-400 p-4 rounded overflow-x-auto text-sm max-h-96 overflow-y-auto">
      {JSON.stringify(data, null, 2)}
    </pre>
  )
}

function TextViewer({ text }: { text: string | null }) {
  if (!text) {
    return <span className="text-gray-400 italic">No data</span>
  }
  
  return (
    <pre className="bg-gray-100 p-4 rounded overflow-x-auto text-sm max-h-96 overflow-y-auto whitespace-pre-wrap">
      {text}
    </pre>
  )
}

export default function OCRDebugPanel({ jobId }: OCRDebugPanelProps) {
  const { user } = useAuth()
  const [debugData, setDebugData] = useState<DebugData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isExpanded, setIsExpanded] = useState(false)

  // Debug logging
  console.log('OCRDebugPanel - user:', user, 'role:', user?.role)

  // Show debug info if not admin
  if (user?.role !== 'admin') {
    return (
      <div className="text-sm text-gray-500">
        Debug panel hidden (user role: {user?.role || 'not loaded'})
      </div>
    )
  }

  const fetchDebugData = async () => {
    setLoading(true)
    setError(null)
    
    try {
      const response = await apiClient.getJobDebugData(jobId)
      setDebugData(response.data)
    } catch (err: unknown) {
      const errorMessage = err instanceof Error ? err.message : 'Unknown error'
      setError(errorMessage)
    } finally {
      setLoading(false)
    }
  }

  const handleToggle = () => {
    if (!isExpanded && !debugData) {
      fetchDebugData()
    }
    setIsExpanded(!isExpanded)
  }

  const renderImageQuality = (metrics: any) => {
    if (!metrics) return <JsonViewer data={null} />
    
    return (
      <div className="space-y-2">
        <div className="flex items-center">
          <QualityIndicator value={metrics.blur_score} threshold={100} />
          <span>Blur Score: {metrics.blur_score?.toFixed(2)}</span>
        </div>
        <div className="flex items-center">
          <QualityIndicator value={metrics.contrast_level} threshold={30} />
          <span>Contrast Level: {metrics.contrast_level?.toFixed(2)}</span>
        </div>
        <div className="flex items-center">
          <QualityIndicator value={Math.abs(metrics.skew_angle || 0)} threshold={5} inverse />
          <span>Skew Angle: {metrics.skew_angle?.toFixed(2)}°</span>
        </div>
        <div className="flex items-center">
          <span className={`inline-block w-3 h-3 rounded-full ${metrics.glare_detected ? 'bg-red-500' : 'bg-green-500'} mr-2`} />
          <span>Glare Detected: {metrics.glare_detected ? 'Yes' : 'No'}</span>
        </div>
        <div className="mt-4">
          <JsonViewer data={metrics} />
        </div>
      </div>
    )
  }

  const renderValidationResults = (results: any) => {
    if (!results) return <JsonViewer data={null} />
    
    return (
      <div className="space-y-3">
        <div className="flex items-center gap-2">
          <span className="font-medium">Overall:</span>
          <ValidationBadge passed={results.passed} />
        </div>
        {results.checks && (
          <div className="space-y-2">
            {results.checks.map((check: any, idx: number) => (
              <div key={idx} className="flex items-center gap-2 pl-4">
                <ValidationBadge passed={check.passed} />
                <span>{check.name}: {check.message}</span>
              </div>
            ))}
          </div>
        )}
        <div className="mt-4">
          <JsonViewer data={results} />
        </div>
      </div>
    )
  }

  const renderStructureScore = (score: any) => {
    if (!score) return <JsonViewer data={null} />
    
    return (
      <div className="space-y-2">
        <div className="flex items-center">
          <QualityIndicator value={score.overall_score} threshold={0.6} />
          <span className="font-medium">Overall Score: {(score.overall_score * 100).toFixed(1)}%</span>
        </div>
        <div className="pl-4 space-y-1 text-sm">
          <div>Anchor Coverage: {(score.anchor_coverage * 100).toFixed(1)}%</div>
          <div>Table Coherence: {(score.table_coherence * 100).toFixed(1)}%</div>
          <div>Spatial Consistency: {(score.spatial_consistency * 100).toFixed(1)}%</div>
        </div>
        <div className="mt-4">
          <JsonViewer data={score} />
        </div>
      </div>
    )
  }

  return (
    <div className="mt-6 border-t pt-6">
      <button
        onClick={handleToggle}
        className="flex items-center gap-2 text-sm font-medium text-gray-600 hover:text-gray-900"
      >
        <span>{isExpanded ? '▼' : '▶'}</span>
        <span>Debug Data (Admin Only)</span>
      </button>
      
      {isExpanded && (
        <div className="mt-4">
          {loading && (
            <div className="text-center py-4">
              <span className="text-gray-500">Loading debug data...</span>
            </div>
          )}
          
          {error && (
            <div className="bg-red-50 text-red-700 p-4 rounded">
              {error}
            </div>
          )}
          
          {debugData && (
            <div className="space-y-2">
              <div className="text-sm text-gray-500 mb-4">
                Created: {debugData.created_at || 'Unknown'}
              </div>
              
              {/* OCR Stages */}
              <h3 className="font-medium text-gray-900 mt-4 mb-2">OCR Processing Stages</h3>
              
              <CollapsibleSection title={STAGE_LABELS.raw_ocr_result}>
                <JsonViewer data={debugData.stages.raw_ocr_result} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.text_blocks}>
                <JsonViewer data={debugData.stages.text_blocks} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.layout_result}>
                <JsonViewer data={debugData.stages.layout_result} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.anchor_results}>
                <JsonViewer data={debugData.stages.anchor_results} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.table_results}>
                <JsonViewer data={debugData.stages.table_results} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.preprocessing_metadata}>
                <JsonViewer data={debugData.stages.preprocessing_metadata} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.image_quality_metrics}>
                {renderImageQuality(debugData.stages.image_quality_metrics)}
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.structure_quality_score}>
                {renderStructureScore(debugData.stages.structure_quality_score)}
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.validation_results}>
                {renderValidationResults(debugData.stages.validation_results)}
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.structured_text}>
                <TextViewer text={debugData.stages.structured_text} />
              </CollapsibleSection>
              
              {/* LLM Stages */}
              <h3 className="font-medium text-gray-900 mt-6 mb-2">LLM Processing Stages</h3>
              
              <CollapsibleSection title={STAGE_LABELS.llm_prompt}>
                <TextViewer text={debugData.stages.llm_prompt} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.llm_raw_response}>
                <TextViewer text={debugData.stages.llm_raw_response} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.llm_parsed_result}>
                <JsonViewer data={debugData.stages.llm_parsed_result} />
              </CollapsibleSection>
              
              <CollapsibleSection title={STAGE_LABELS.llm_merged_result}>
                <JsonViewer data={debugData.stages.llm_merged_result} />
              </CollapsibleSection>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
