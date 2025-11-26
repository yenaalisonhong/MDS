import { useState } from 'react'
import FileUpload from './components/FileUpload'
import RegionalSummaryTable from './components/RegionalSummaryTable'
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
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1>통계청 데이터 분석 도구</h1>
        <p>엑셀 파일을 업로드하여 데이터를 분석하고 보도자료를 생성하세요</p>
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
              <div style={{ marginTop: '2rem', padding: '1rem', backgroundColor: '#f0f8ff', borderRadius: '8px', textAlign: 'center' }}>
                <p>엑셀 파일 구조를 분석하고 있습니다...</p>
              </div>
            )}
            
            {excelStructure && excelStructure.success && (
              <div style={{ marginTop: '2rem', padding: '1.5rem', backgroundColor: 'white', borderRadius: '8px', boxShadow: '0 2px 4px rgba(0,0,0,0.1)' }}>
                <h2 style={{ fontSize: '1.3rem', marginBottom: '1rem', color: '#333' }}>📊 엑셀 파일 분석 결과</h2>
                <div style={{ marginBottom: '1rem' }}>
                  <p><strong>파일명:</strong> {excelStructure.analysis.filename}</p>
                  <p><strong>전체 시트 수:</strong> {excelStructure.analysis.total_sheets}개</p>
                </div>
                
                <div style={{ marginTop: '1.5rem' }}>
                  <h3 style={{ fontSize: '1.1rem', marginBottom: '0.5rem', color: '#0066cc' }}>✅ 추출 가능한 지표 ({excelStructure.analysis.matched_indicators.length}개)</h3>
                  <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                    {excelStructure.analysis.matched_indicators.map((item, idx) => (
                      <li key={idx} style={{ padding: '0.5rem', marginBottom: '0.5rem', backgroundColor: '#e8f5e9', borderRadius: '4px' }}>
                        <strong>{item.indicator}</strong> → 시트: <code>{item.sheet_name}</code>
                      </li>
                    ))}
                  </ul>
                </div>
                
                {excelStructure.analysis.unmatched_sheets.length > 0 && (
                  <div style={{ marginTop: '1.5rem' }}>
                    <h3 style={{ fontSize: '1.1rem', marginBottom: '0.5rem', color: '#999' }}>📋 기타 시트 ({excelStructure.analysis.unmatched_sheets.length}개)</h3>
                    <ul style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                      {excelStructure.analysis.unmatched_sheets.map((sheet, idx) => (
                        <li key={idx} style={{ padding: '0.5rem', marginBottom: '0.25rem', backgroundColor: '#f5f5f5', borderRadius: '4px', fontSize: '0.9rem' }}>
                          {sheet}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                
                <div style={{ marginTop: '1.5rem', padding: '1rem', backgroundColor: '#fff3cd', borderRadius: '4px', border: '1px solid #ffc107' }}>
                  <p style={{ margin: 0, fontSize: '0.9rem' }}>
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
                  <button onClick={handleReset} className="reset-button">
                    새 파일 업로드
                  </button>
                </div>
                <RegionalSummaryTable data={appState.regionalSummary} />
              </div>
            )}

            {!appState.regionalSummary && appState.error && (
              <div className="error-container" style={{ padding: '2rem', textAlign: 'center' }}>
                <h2 style={{ color: '#d32f2f', marginBottom: '1rem' }}>오류 발생</h2>
                <p style={{ marginBottom: '2rem', color: '#666' }}>{appState.error}</p>
                <button onClick={handleReset} className="reset-button" style={{ 
                  padding: '0.75rem 1.5rem',
                  backgroundColor: '#0066cc',
                  color: 'white',
                  border: 'none',
                  borderRadius: '4px',
                  cursor: 'pointer',
                  fontSize: '1rem'
                }}>
                  다시 시도
                </button>
                <div style={{ marginTop: '2rem', padding: '1rem', backgroundColor: '#f5f5f5', borderRadius: '4px', textAlign: 'left' }}>
                  <h3 style={{ fontSize: '0.9rem', marginBottom: '0.5rem' }}>확인 사항:</h3>
                  <ul style={{ fontSize: '0.85rem', color: '#666', margin: 0, paddingLeft: '1.5rem' }}>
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

