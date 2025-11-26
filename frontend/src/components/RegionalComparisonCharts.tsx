import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine, Cell } from 'recharts'
import { RegionalSummaryResponse } from '../types'
import './RegionalComparisonCharts.css'

interface RegionalComparisonChartsProps {
  data: RegionalSummaryResponse
}

const INDICATORS = [
  { key: 'manufacturing', label: '광공업생산', color: '#667eea' },
  { key: 'service', label: '서비스업생산', color: '#764ba2' },
  { key: 'retail', label: '소매판매', color: '#f093fb' },
  { key: 'export', label: '수출', color: '#4facfe' },
  { key: 'employment', label: '고용률', color: '#43e97b' },
  { key: 'price', label: '소비자물가', color: '#fa709a' },
]

function RegionalComparisonCharts({ data }: RegionalComparisonChartsProps) {
  const formatValue = (value: number | null | undefined): number => {
    if (value === null || value === undefined) return 0
    return value
  }

  const prepareChartData = (indicatorKey: string) => {
    const regions = data.data.regions.map(region => {
      let value: number | null | undefined
      
      switch (indicatorKey) {
        case 'manufacturing':
          value = region.manufacturing
          break
        case 'service':
          value = region.service
          break
        case 'retail':
          value = region.retail
          break
        case 'export':
          value = region.export
          break
        case 'employment':
          value = region.employment
          break
        case 'price':
          value = region.price
          break
        default:
          value = null
      }
      
      return {
        name: region.name,
        value: formatValue(value),
        isNational: false,
      }
    })

    // 전국 데이터가 있으면 추가
    if (data.data.national) {
      let nationalValue: number | null | undefined
      
      switch (indicatorKey) {
        case 'manufacturing':
          nationalValue = data.data.national.manufacturing
          break
        case 'service':
          nationalValue = data.data.national.service
          break
        case 'retail':
          nationalValue = data.data.national.retail
          break
        case 'export':
          nationalValue = data.data.national.export
          break
        case 'employment':
          nationalValue = data.data.national.employment
          break
        case 'price':
          nationalValue = data.data.national.price
          break
        default:
          nationalValue = null
      }
      
      const formattedValue = formatValue(nationalValue)
      if (formattedValue !== 0 || nationalValue !== null) {
        regions.push({
          name: '전국',
          value: formattedValue,
          isNational: true,
        })
      }
    }

    return regions
  }

  const getNationalValue = (indicatorKey: string): number | null => {
    if (!data.data.national) return null
    
    switch (indicatorKey) {
      case 'manufacturing':
        return data.data.national.manufacturing ?? null
      case 'service':
        return data.data.national.service ?? null
      case 'retail':
        return data.data.national.retail ?? null
      case 'export':
        return data.data.national.export ?? null
      case 'employment':
        return data.data.national.employment ?? null
      case 'price':
        return data.data.national.price ?? null
      default:
        return null
    }
  }

  const getTopAndBottomRegions = (indicatorKey: string) => {
    // 전국을 제외한 지역 데이터만 필터링
    const regionsOnly = data.data.regions
      .map(region => {
        let value: number | null | undefined
        
        switch (indicatorKey) {
          case 'manufacturing':
            value = region.manufacturing
            break
          case 'service':
            value = region.service
            break
          case 'retail':
            value = region.retail
            break
          case 'export':
            value = region.export
            break
          case 'employment':
            value = region.employment
            break
          case 'price':
            value = region.price
            break
          default:
            value = null
        }
        
        return {
          name: region.name,
          value: value !== null && value !== undefined ? value : 0,
          hasValue: value !== null && value !== undefined,
        }
      })
      .filter(region => region.hasValue)
      .sort((a, b) => b.value - a.value)
    
    const top3 = regionsOnly.slice(0, 3)
    const bottom3 = regionsOnly.slice(-3).reverse()
    
    return { top3, bottom3 }
  }

  const formatValueForDisplay = (value: number, indicatorKey: string): string => {
    if (indicatorKey === 'price') {
      return value.toFixed(1)
    }
    return value >= 0 ? `+${value.toFixed(1)}%` : `${value.toFixed(1)}%`
  }

  const renderChart = (indicator: typeof INDICATORS[0]) => {
    const chartData = prepareChartData(indicator.key)
    const nationalValue = getNationalValue(indicator.key)
    const { top3, bottom3 } = getTopAndBottomRegions(indicator.key)
    
    return (
      <div key={indicator.key} className="comparison-chart-item">
        <h4 className="chart-title">{indicator.label}</h4>
        <ResponsiveContainer width="100%" height={450}>
          <BarChart 
            data={chartData} 
            margin={{ top: 20, right: 30, left: 20, bottom: 80 }}
          >
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis 
              dataKey="name" 
              angle={-45}
              textAnchor="end"
              height={80}
              interval={0}
              tick={{ fontSize: 11 }}
            />
            <YAxis />
            <Tooltip 
              formatter={(value: number) => {
                if (indicator.key === 'price') {
                  return `${value.toFixed(1)}`
                }
                return value >= 0 ? `+${value.toFixed(1)}%` : `${value.toFixed(1)}%`
              }}
            />
            <Bar 
              dataKey="value" 
              fill={indicator.color}
              radius={[4, 4, 0, 0]}
            >
              {chartData.map((entry, index) => (
                <Cell 
                  key={`cell-${index}`} 
                  fill={entry.isNational ? '#ff0000' : indicator.color} 
                />
              ))}
            </Bar>
            {nationalValue !== null && (
              <ReferenceLine 
                y={nationalValue} 
                stroke="#ff0000" 
                strokeWidth={2}
                strokeDasharray="5 5"
                label={{ 
                  value: `전국: ${indicator.key === 'price' ? nationalValue.toFixed(1) : (nationalValue >= 0 ? `+${nationalValue.toFixed(1)}%` : `${nationalValue.toFixed(1)}%`)}`, 
                  position: "right",
                  fill: "#ff0000",
                  fontSize: 12,
                  fontWeight: "bold"
                }}
              />
            )}
          </BarChart>
        </ResponsiveContainer>
        <div className="chart-summary">
          <div className="summary-section">
            <span className="summary-label">상위 지역:</span>
            <span className="summary-values">
              {top3.map((region, idx) => (
                <span key={idx} className="summary-item">
                  {region.name} ({formatValueForDisplay(region.value, indicator.key)})
                  {idx < top3.length - 1 && ', '}
                </span>
              ))}
            </span>
          </div>
          <div className="summary-section">
            <span className="summary-label">하위 지역:</span>
            <span className="summary-values">
              {bottom3.map((region, idx) => (
                <span key={idx} className="summary-item">
                  {region.name} ({formatValueForDisplay(region.value, indicator.key)})
                  {idx < bottom3.length - 1 && ', '}
                </span>
              ))}
            </span>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="regional-comparison-charts-container">
      <h3 className="comparison-charts-title">지역별 지표 비교</h3>
      <div className="charts-grid">
        {INDICATORS.map(indicator => renderChart(indicator))}
      </div>
    </div>
  )
}

export default RegionalComparisonCharts

