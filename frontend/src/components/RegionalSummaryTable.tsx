import { RegionalSummaryResponse } from '../types'
import './RegionalSummaryTable.css'

interface RegionalSummaryTableProps {
  data: RegionalSummaryResponse
}

function RegionalSummaryTable({ data }: RegionalSummaryTableProps) {
  const formatValue = (value: number | null | undefined): string => {
    if (value === null || value === undefined) return '-'
    return value.toFixed(1)
  }

  const formatPercentage = (value: number | null | undefined): string => {
    if (value === null || value === undefined) return '-'
    const formatted = value.toFixed(1)
    return value >= 0 ? `+${formatted}` : formatted
  }

  return (
    <div className="regional-summary-container">
      <h2 className="regional-summary-title">{data.quarter || '2025년 2/4분기'} 지역경제동향</h2>
      <h3 className="regional-summary-subtitle-main">Ⅰ 요약</h3>
      
      {data.summary_text && (
        <div className="regional-summary-text">
          {data.summary_text.split('\n').map((line, index) => (
            <p key={index} style={{ margin: '0.5rem 0', whiteSpace: 'pre-line' }}>
              {line}
            </p>
          ))}
        </div>
      )}
      
      <h3 className="regional-summary-table-title">{data.quarter || '2025년 2/4분기'} 주요 지역경제 지표</h3>
      <p className="regional-summary-subtitle">(%)</p>
      
      <div className="regional-summary-table-wrapper">
        <table className="regional-summary-table">
          <thead>
            <tr>
              <th>지역</th>
              <th>광공업생산</th>
              <th>서비스업생산</th>
              <th>소매판매</th>
              <th>수출</th>
              <th>고용률</th>
              <th>소비자물가</th>
            </tr>
          </thead>
          <tbody>
            {data.data.regions.map((region, index) => (
              <tr key={region.name || index}>
                <td className="region-name">{region.name}</td>
                <td className={region.manufacturing !== null && region.manufacturing < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(region.manufacturing)}
                </td>
                <td className={region.service !== null && region.service < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(region.service)}
                </td>
                <td className={region.retail !== null && region.retail < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(region.retail)}
                </td>
                <td className={region.export !== null && region.export < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(region.export)}
                </td>
                <td className={region.employment !== null && region.employment < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(region.employment)}
                </td>
                <td className={region.price !== null && region.price < 0 ? 'negative' : 'positive'}>
                  {formatValue(region.price)}
                </td>
              </tr>
            ))}
            {data.data.national && (
              <tr className="national-row">
                <td className="region-name national-label">전국</td>
                <td className={(data.data.national.manufacturing ?? null) !== null && (data.data.national.manufacturing ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(data.data.national.manufacturing ?? null)}
                </td>
                <td className={(data.data.national.service ?? null) !== null && (data.data.national.service ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(data.data.national.service ?? null)}
                </td>
                <td className={(data.data.national.retail ?? null) !== null && (data.data.national.retail ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(data.data.national.retail ?? null)}
                </td>
                <td className={(data.data.national.export ?? null) !== null && (data.data.national.export ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(data.data.national.export ?? null)}
                </td>
                <td className={(data.data.national.employment ?? null) !== null && (data.data.national.employment ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatPercentage(data.data.national.employment ?? null)}
                </td>
                <td className={(data.data.national.price ?? null) !== null && (data.data.national.price ?? 0) < 0 ? 'negative' : 'positive'}>
                  {formatValue(data.data.national.price ?? null)}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default RegionalSummaryTable

