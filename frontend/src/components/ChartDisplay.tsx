import {
  LineChart,
  Line,
  BarChart,
  Bar,
  PieChart,
  Pie,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
  Cell,
} from 'recharts'
import { ChartData } from '../types'
import './ChartDisplay.css'

interface ChartDisplayProps {
  chartType: 'line' | 'bar' | 'pie' | 'area'
  chartData: ChartData
}

const COLORS = [
  '#667eea',
  '#764ba2',
  '#f093fb',
  '#4facfe',
  '#00f2fe',
  '#43e97b',
  '#fa709a',
  '#fee140',
]

function ChartDisplay({ chartType, chartData }: ChartDisplayProps) {
  // 데이터 유효성 검사
  if (!chartData || !chartData.datasets || chartData.datasets.length === 0) {
    console.error('ChartDisplay: chartData 또는 datasets가 없습니다', chartData)
    return <div className="chart-container">차트 데이터가 없습니다.</div>
  }

  const firstDataset = chartData.datasets[0]
  if (!firstDataset || !firstDataset.data || firstDataset.data.length === 0) {
    console.error('ChartDisplay: firstDataset 또는 data가 없습니다', firstDataset)
    return <div className="chart-container">차트 데이터가 없습니다.</div>
  }

  // 디버깅용 로그
  console.log('ChartDisplay 데이터:', {
    chartType,
    labels: chartData.labels?.length,
    datasets: chartData.datasets.length,
    dataLength: firstDataset.data.length,
    sampleData: firstDataset.data.slice(0, 3)
  })

  const renderChart = () => {

    switch (chartType) {
      case 'line':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={formatDataForRecharts()}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              {chartData.datasets.map((dataset, idx) => (
                <Line
                  key={idx}
                  type="monotone"
                  dataKey={dataset.label}
                  stroke={dataset.borderColor || COLORS[idx % COLORS.length]}
                  strokeWidth={2}
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        )

      case 'bar':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={formatDataForRecharts()} margin={{ bottom: 60, top: 20, right: 30, left: 20 }}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis 
                dataKey="name" 
                angle={-45}
                textAnchor="end"
                height={80}
                interval={0}
                tick={{ fontSize: 12 }}
              />
              <YAxis />
              <Tooltip />
              <Legend />
              {chartData.datasets.map((dataset, idx) => (
                <Bar
                  key={idx}
                  dataKey={dataset.label}
                  fill={dataset.backgroundColor as string || COLORS[idx % COLORS.length]}
                />
              ))}
            </BarChart>
          </ResponsiveContainer>
        )

      case 'pie':
        const pieDataLength = Math.min(
          firstDataset.data.length,
          chartData.labels?.length || firstDataset.data.length
        )
        const pieData = firstDataset.data.slice(0, pieDataLength).map((value, idx) => ({
          name: chartData.labels?.[idx] || `항목 ${idx + 1}`,
          value,
        }))
        return (
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={pieData}
                cx="50%"
                cy="50%"
                labelLine={false}
                label={({ name, percent }) => `${name}: ${(percent * 100).toFixed(0)}%`}
                outerRadius={100}
                fill="#8884d8"
                dataKey="value"
              >
                {pieData.map((entry, index) => (
                  <Cell
                    key={`cell-${index}`}
                    fill={COLORS[index % COLORS.length]}
                  />
                ))}
              </Pie>
              <Tooltip />
              <Legend />
            </PieChart>
          </ResponsiveContainer>
        )

      case 'area':
        return (
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={formatDataForRecharts()}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="name" />
              <YAxis />
              <Tooltip />
              <Legend />
              {chartData.datasets.map((dataset, idx) => (
                <Area
                  key={idx}
                  type="monotone"
                  dataKey={dataset.label}
                  stroke={dataset.borderColor || COLORS[idx % COLORS.length]}
                  fill={dataset.backgroundColor as string || COLORS[idx % COLORS.length]}
                  fillOpacity={0.6}
                />
              ))}
            </AreaChart>
          </ResponsiveContainer>
        )

      default:
        return <div>지원하지 않는 차트 타입입니다.</div>
    }
  }

  const formatDataForRecharts = () => {
    if (!chartData || !chartData.datasets || chartData.datasets.length === 0) {
      return []
    }

    const firstDataset = chartData.datasets[0]
    const dataLength = firstDataset.data.length

    if (!chartData.labels || chartData.labels.length === 0) {
      return firstDataset.data.map((value, idx) => ({
        name: `항목 ${idx + 1}`,
        ...chartData.datasets.reduce((acc, dataset) => {
          if (dataset.data && idx < dataset.data.length) {
            acc[dataset.label] = dataset.data[idx]
          }
          return acc
        }, {} as Record<string, number>),
      }))
    }

    // labels와 data 길이 중 작은 값만큼만 처리
    const minLength = Math.min(chartData.labels.length, dataLength)
    
    return chartData.labels.slice(0, minLength).map((label, idx) => ({
      name: label,
      ...chartData.datasets.reduce((acc, dataset) => {
        if (dataset.data && idx < dataset.data.length) {
          acc[dataset.label] = dataset.data[idx]
        }
        return acc
      }, {} as Record<string, number>),
    }))
  }

  return <div className="chart-container">{renderChart()}</div>
}

export default ChartDisplay

