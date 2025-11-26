import { useState } from 'react'
import FileUpload from './components/FileUpload'
import AnalysisResults from './components/AnalysisResults'
import MarkdownViewer from './components/MarkdownViewer'
import { AppState } from './types'
import './App.css'

function App() {
  const [appState, setAppState] = useState<AppState>({
    file: null,
    isUploading: false,
    analysisResults: null,
    markdown: null,
    error: null,
  })

  const handleFileUpload = async (file: File) => {
    setAppState(prev => ({ ...prev, file, isUploading: true, error: null }))

    try {
      const formData = new FormData()
      formData.append('file', file)

      const response = await fetch('/api/upload', {
        method: 'POST',
        body: formData,
      })

      if (!response.ok) {
        throw new Error('파일 업로드에 실패했습니다.')
      }

      const data = await response.json()

      setAppState(prev => ({
        ...prev,
        isUploading: false,
        analysisResults: data.analysisResults || null,
        markdown: data.markdown || null,
      }))
    } catch (error) {
      setAppState(prev => ({
        ...prev,
        isUploading: false,
        error: error instanceof Error ? error.message : '알 수 없는 오류가 발생했습니다.',
      }))
    }
  }

  const handleReset = () => {
    setAppState({
      file: null,
      isUploading: false,
      analysisResults: null,
      markdown: null,
      error: null,
    })
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1>통계청 데이터 분석 도구</h1>
        <p>엑셀 파일을 업로드하여 데이터를 분석하고 보도자료를 생성하세요</p>
      </header>

      <main className="app-main">
        {!appState.analysisResults ? (
          <FileUpload
            onFileUpload={handleFileUpload}
            isUploading={appState.isUploading}
            error={appState.error}
          />
        ) : (
          <>
            <div className="results-container">
              <div className="results-header">
                <h2>분석 결과</h2>
                <button onClick={handleReset} className="reset-button">
                  새 파일 업로드
                </button>
              </div>
              <AnalysisResults results={appState.analysisResults} />
            </div>

            {appState.markdown && (
              <div className="markdown-container">
                <div className="markdown-header">
                  <h2>보도자료 (마크다운)</h2>
                  <button
                    onClick={() => {
                      const blob = new Blob([appState.markdown!], { type: 'text/markdown' })
                      const url = URL.createObjectURL(blob)
                      const a = document.createElement('a')
                      a.href = url
                      a.download = '보도자료.md'
                      a.click()
                      URL.revokeObjectURL(url)
                    }}
                    className="download-button"
                  >
                    다운로드
                  </button>
                </div>
                <MarkdownViewer markdown={appState.markdown} />
              </div>
            )}
          </>
        )}
      </main>
    </div>
  )
}

export default App


