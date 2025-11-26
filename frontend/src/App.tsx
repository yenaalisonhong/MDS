import { useState } from 'react'
import FileUpload from './components/FileUpload'
import RegionalSummaryTable from './components/RegionalSummaryTable'
import RegionalComparisonCharts from './components/RegionalComparisonCharts'
import { AppState, RegionalSummaryResponse, ExcelStructureAnalysis } from './types'
import './App.css'

function App() {
  const [appState, setAppState] = useState<AppState>({
    file: null,
    isUploading: false,
    analysisResults: null,
    analysisSummary: null,
    fullPressRelease: null,
    markdown: null,
    regionalSummary: null,
    error: null,
  })
  
  const [excelStructure, setExcelStructure] = useState<ExcelStructureAnalysis | null>(null)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [isGeneratingMarkdown, setIsGeneratingMarkdown] = useState(false)
  const [generatedMarkdown, setGeneratedMarkdown] = useState<{content: string, filename: string} | null>(null)

  const handleFileUpload = async (file: File) => {
    setAppState(prev => ({ ...prev, file, isUploading: true, error: null }))
    setExcelStructure(null)
    setIsAnalyzing(true)

    try {
      console.log('파일 업로드 시작:', file.name, file.size, 'bytes')

      // 1단계: 엑셀 파일 구조 분석
      const formDataAnalysis = new FormData()
      formDataAnalysis.append('file', file)
      
      const analysisResponse = await fetch('/api/analyze-excel-structure', {
        method: 'POST',
        body: formDataAnalysis,
      })

      if (analysisResponse.ok) {
        const structure: ExcelStructureAnalysis = await analysisResponse.json()
        setExcelStructure(structure)
        console.log('엑셀 파일 구조 분석 결과:', structure)
      } else {
        console.warn('엑셀 파일 구조 분석 실패')
      }
      
      setIsAnalyzing(false)

      // 2단계: 지역경제동향 요약 데이터 추출
      const formDataRegional = new FormData()
      formDataRegional.append('file', file)
      
      const regionalResponse = await fetch('/api/extract-regional-summary', {
        method: 'POST',
        body: formDataRegional,
      })

      console.log('서버 응답 상태:', regionalResponse.status, regionalResponse.statusText)

      if (!regionalResponse.ok) {
        // 네트워크 에러 또는 연결 실패
        if (regionalResponse.status === 0 || regionalResponse.status === 404) {
          throw new Error('백엔드 서버에 연결할 수 없습니다. 백엔드 서버(포트 8000)가 실행 중인지 확인해주세요.')
        }
        
        let errorMessage = '지역경제동향 데이터를 가져올 수 없습니다.'
        try {
          const errorData = await regionalResponse.json()
          // FastAPI는 detail 필드를 사용합니다
          if (errorData.detail) {
            errorMessage = errorData.detail
          } else if (errorData.message) {
            errorMessage = errorData.message
          }
        } catch {
          // JSON 파싱 실패 시 기본 메시지 사용
          if (regionalResponse.status === 404) {
            errorMessage = 'API 엔드포인트를 찾을 수 없습니다. 백엔드 서버가 실행 중인지 확인해주세요.'
          } else {
            errorMessage = `서버 오류 (${regionalResponse.status}): ${regionalResponse.statusText}`
          }
        }
        
        throw new Error(errorMessage)
      }

      const regionalSummary: RegionalSummaryResponse = await regionalResponse.json()

      console.log('지역경제동향 요약 데이터:', regionalSummary)

      setAppState(prev => ({
        ...prev,
        isUploading: false,
        regionalSummary: regionalSummary,
        analysisResults: null,
        analysisSummary: null,
        fullPressRelease: null,
        markdown: null,
      }))
    } catch (error) {
      console.error('파일 업로드 오류:', error)
      
      let errorMessage = '알 수 없는 오류가 발생했습니다.'
      
      if (error instanceof TypeError && error.message.includes('fetch')) {
        errorMessage = '네트워크 오류가 발생했습니다. 백엔드 서버(포트 8000)가 실행 중인지 확인해주세요.'
      } else if (error instanceof Error) {
        errorMessage = error.message
      }
      
      setAppState(prev => ({
        ...prev,
        isUploading: false,
        error: errorMessage,
        regionalSummary: null,
      }))
    }
  }

  const handleReset = () => {
    setAppState({
      file: null,
      isUploading: false,
      analysisResults: null,
      analysisSummary: null,
      fullPressRelease: null,
      markdown: null,
      regionalSummary: null,
      error: null,
    })
    setGeneratedMarkdown(null)
    setExcelStructure(null)
  }

  const handleGenerateMarkdown = async () => {
    if (!appState.file) {
      alert('먼저 엑셀 파일을 업로드해주세요.')
      return
    }

    setIsGeneratingMarkdown(true)
    setGeneratedMarkdown(null)

    try {
      const formData = new FormData()
      formData.append('file', appState.file)

      const response = await fetch('/api/generate-markdown', {
        method: 'POST',
        body: formData,
      })

      if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: '마크다운 생성에 실패했습니다.' }))
        throw new Error(errorData.detail || '마크다운 생성에 실패했습니다.')
      }

      const result = await response.json()
      
      if (result.success && result.markdown) {
        setGeneratedMarkdown({
          content: result.markdown,
          filename: result.filename || '보도자료_생성.md'
        })
      } else {
        throw new Error('마크다운 생성에 실패했습니다.')
      }
    } catch (error) {
      console.error('마크다운 생성 오류:', error)
      setAppState(prev => ({
        ...prev,
        error: error instanceof Error ? error.message : '마크다운 생성 중 오류가 발생했습니다.'
      }))
    } finally {
      setIsGeneratingMarkdown(false)
    }
  }

  const handleDownloadMarkdown = () => {
    if (!generatedMarkdown) {
      return
    }

    const blob = new Blob([generatedMarkdown.content], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = generatedMarkdown.filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-content">
          <img src="/logo.png" alt="국가데이터처 로고" className="logo" />
          <div className="header-text">
            <h1>지역경제동향 보도자료 자동생성 프로그램</h1>
            <p>엑셀 파일을 업로드하여 데이터를 분석하고 보도자료를 생성하세요</p>
          </div>
        </div>
      </header>

      <main className="app-main">
        {!appState.regionalSummary && !appState.error ? (
          <>
            <FileUpload
              onFileUpload={handleFileUpload}
              isUploading={appState.isUploading || isAnalyzing}
              error={appState.error}
            />
            
            {isAnalyzing && (
              <div className="analyzing-status">
                <p>엑셀 파일 구조를 분석하고 있습니다...</p>
              </div>
            )}
            
            {excelStructure && excelStructure.success && (
              <div className="analysis-result-container">
                <h2>📊 엑셀 파일 분석 결과</h2>
                <div style={{ marginBottom: '1rem' }}>
                  <p><strong>파일명:</strong> {excelStructure.analysis.filename}</p>
                  <p><strong>전체 시트 수:</strong> {excelStructure.analysis.total_sheets}개</p>
                </div>
                
                <div className="matched-indicators">
                  <h3>✅ 추출 가능한 지표 ({excelStructure.analysis.matched_indicators.length}개)</h3>
                  <ul>
                    {excelStructure.analysis.matched_indicators.map((item, idx) => (
                      <li key={idx}>
                        <strong>{item.indicator}</strong> → 시트: <code>{item.sheet_name}</code>
                      </li>
                    ))}
                  </ul>
                </div>
                
                {excelStructure.analysis.unmatched_sheets.length > 0 && (
                  <div className="unmatched-sheets">
                    <h3>📋 기타 시트 ({excelStructure.analysis.unmatched_sheets.length}개)</h3>
                    <ul>
                      {excelStructure.analysis.unmatched_sheets.map((sheet, idx) => (
                        <li key={idx}>{sheet}</li>
                      ))}
                    </ul>
                  </div>
                )}
                
                <div className="analysis-info-box">
                  <p>
                    <strong>💡 추출될 데이터:</strong> 위 {excelStructure.analysis.matched_indicators.length}개 지표의 지역별 전년동분기대비 변화율이 계산되어 표시됩니다.
                  </p>
                </div>
              </div>
            )}
          </>
        ) : (
          <>
            {appState.regionalSummary && appState.regionalSummary.success && (
              <div className="regional-summary-container">
                <div className="results-header">
                  <h2>지역경제동향 요약</h2>
                  <div className="button-group">
                    <button 
                      onClick={handleGenerateMarkdown} 
                      className="reset-button primary-button"
                      disabled={isGeneratingMarkdown}
                    >
                      {isGeneratingMarkdown ? '마크다운 생성 중...' : '보도자료 마크다운 생성'}
                    </button>
                    {generatedMarkdown && (
                      <button 
                        onClick={handleDownloadMarkdown} 
                        className="reset-button secondary-button"
                      >
                        마크다운 다운로드
                      </button>
                    )}
                    <button onClick={handleReset} className="reset-button outline-button">
                      새 파일 업로드
                    </button>
                  </div>
                </div>
                <RegionalSummaryTable data={appState.regionalSummary} />
                <RegionalComparisonCharts data={appState.regionalSummary} />
                {generatedMarkdown && (
                  <div className="markdown-success-box">
                    <h3>✅ 마크다운 파일이 생성되었습니다</h3>
                    <p>
                      파일명: <strong>{generatedMarkdown.filename}</strong>
                    </p>
                    <p style={{ margin: 0, fontSize: '0.9rem' }}>
                      위의 "마크다운 다운로드" 버튼을 클릭하여 파일을 다운로드하세요.
                    </p>
                  </div>
                )}
              </div>
            )}

            {!appState.regionalSummary && appState.error && (
              <div className="error-container">
                <h2>오류 발생</h2>
                <p>{appState.error}</p>
                <button onClick={handleReset} className="reset-button primary-button">
                  다시 시도
                </button>
                <div className="error-help-box">
                  <h3>확인 사항:</h3>
                  <ul>
                    <li>백엔드 서버가 포트 8000에서 실행 중인지 확인하세요</li>
                    <li>엑셀 파일에 각 지표별 시트(광공업생산, 서비스업생산, 소매판매, 수출, 고용률, 소비자물가)가 있는지 확인하세요</li>
                    <li>각 시트에 지역별 데이터가 올바르게 입력되어 있는지 확인하세요</li>
                  </ul>
                </div>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  )
}

export default App

