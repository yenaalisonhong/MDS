import { AnalysisResult } from '../types'
import ChartDisplay from './ChartDisplay'
import './AnalysisResults.css'

interface AnalysisResultsProps {
  results: AnalysisResult[]
}

function AnalysisResults({ results }: AnalysisResultsProps) {
  // 디버깅용 로그
  console.log('AnalysisResults 데이터:', results)
  
  return (
    <div className="analysis-results">
      {results.map((result, index) => {
        console.log(`Result ${index + 1}:`, {
          title: result.title,
          chartType: result.chartType,
          chartData: result.chartData,
          insights: result.insights
        })
        
        return (
        <div key={result.id} className="result-card">
          <div className="result-header">
            <span className="result-number">{index + 1}</span>
            <h3 className="result-title">{result.title}</h3>
          </div>

          <div className="result-content">
            <div className="result-description">
              <p>{result.description}</p>
            </div>

            {result.regionalSummary && (
              <div className="result-regional-summary">
                <p style={{ whiteSpace: 'pre-line', fontWeight: 'bold', marginTop: '10px', marginBottom: '10px' }}>
                  {result.regionalSummary}
                </p>
              </div>
            )}

            {result.regionalTable && (
              <div className="result-regional-table" style={{ marginTop: '10px', marginBottom: '10px' }}>
                <div dangerouslySetInnerHTML={{ __html: result.regionalTable.replace(/\n/g, '<br/>') }} />
              </div>
            )}

            <div className="result-chart">
              <ChartDisplay chartType={result.chartType} chartData={result.chartData} />
            </div>

            {result.insights && result.insights.length > 0 && (
              <div className="result-insights">
                <h4>주요 인사이트</h4>
                <ul>
                  {result.insights.map((insight, idx) => (
                    <li key={idx}>{insight}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
        )
      })}
    </div>
  )
}

export default AnalysisResults

