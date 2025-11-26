import { AnalysisResult } from '../types'
import ChartDisplay from './ChartDisplay'
import './AnalysisResults.css'

interface AnalysisResultsProps {
  results: AnalysisResult[]
}

function AnalysisResults({ results }: AnalysisResultsProps) {
  return (
    <div className="analysis-results">
      {results.map((result, index) => (
        <div key={result.id} className="result-card">
          <div className="result-header">
            <span className="result-number">{index + 1}</span>
            <h3 className="result-title">{result.title}</h3>
          </div>

          <div className="result-content">
            <div className="result-description">
              <p>{result.description}</p>
            </div>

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
      ))}
    </div>
  )
}

export default AnalysisResults


