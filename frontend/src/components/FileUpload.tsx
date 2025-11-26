import { useCallback, useState, useRef } from 'react'
import './FileUpload.css'

interface FileUploadProps {
  onFileUpload: (file: File) => void
  isUploading: boolean
  error: string | null
}

function FileUpload({ onFileUpload, isUploading, error }: FileUploadProps) {
  const [isDragging, setIsDragging] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const validateFile = (file: File): boolean => {
    const validExtensions = ['.xlsx', '.xls']
    const fileName = file.name.toLowerCase()
    return validExtensions.some(ext => fileName.endsWith(ext))
  }

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(true)
  }, [])

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
  }, [])

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setIsDragging(false)
    setLocalError(null)

    const files = Array.from(e.dataTransfer.files)
    
    if (files.length === 0) {
      setLocalError('파일이 선택되지 않았습니다.')
      return
    }

    const excelFile = files.find(file => validateFile(file))

    if (!excelFile) {
      setLocalError('엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.')
      return
    }

    if (files.length > 1) {
      setLocalError('한 번에 하나의 파일만 업로드할 수 있습니다.')
      return
    }

    onFileUpload(excelFile)
  }, [onFileUpload])

  const handleFileSelect = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    setLocalError(null)
    
    if (!file) {
      return
    }

    if (!validateFile(file)) {
      setLocalError('엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.')
      // 입력 필드 초기화
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
      return
    }

    onFileUpload(file)
    
    // 입력 필드 초기화하여 같은 파일도 다시 선택할 수 있도록
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }, [onFileUpload])

  const handleAreaClick = useCallback(() => {
    if (!isUploading && fileInputRef.current) {
      fileInputRef.current.click()
    }
  }, [isUploading])

  const displayError = error || localError

  return (
    <div className="file-upload-container">
      <div
        className={`file-upload-area ${isDragging ? 'dragging' : ''} ${isUploading ? 'uploading' : ''}`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onClick={handleAreaClick}
      >
        {isUploading ? (
          <div className="upload-status">
            <div className="spinner"></div>
            <p>파일을 분석하고 있습니다...</p>
          </div>
        ) : (
          <>
            <div className="upload-icon">
              <svg
                width="64"
                height="64"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                <polyline points="17 8 12 3 7 8"></polyline>
                <line x1="12" y1="3" x2="12" y2="15"></line>
              </svg>
            </div>
            <h2>엑셀 파일 업로드</h2>
            <p>파일을 드래그 앤 드롭하거나 클릭하여 선택하세요</p>
            <p className="file-types">지원 형식: .xlsx, .xls</p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xls"
              onChange={handleFileSelect}
              className="file-input"
              disabled={isUploading}
              style={{ display: 'none' }}
            />
          </>
        )}
      </div>

      {displayError && (
        <div className="error-message">
          <svg
            width="20"
            height="20"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
          >
            <circle cx="12" cy="12" r="10"></circle>
            <line x1="12" y1="8" x2="12" y2="12"></line>
            <line x1="12" y1="16" x2="12.01" y2="16"></line>
          </svg>
          {displayError}
        </div>
      )}
    </div>
  )
}

export default FileUpload

