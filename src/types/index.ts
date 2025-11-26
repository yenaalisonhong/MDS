export interface AnalysisResult {
  id: number;
  title: string;
  description: string;
  chartType: 'line' | 'bar' | 'pie' | 'area';
  chartData: ChartData;
  insights: string[];
  regionalSummary?: string;
  regionalTable?: string;
}

export interface ChartData {
  labels?: string[];
  datasets: {
    label: string;
    data: number[];
    backgroundColor?: string | string[];
    borderColor?: string;
  }[];
}

export interface UploadResponse {
  success: boolean;
  message: string;
  analysisResults?: AnalysisResult[];
  markdown?: string;
}

export interface AppState {
  file: File | null;
  isUploading: boolean;
  analysisResults: AnalysisResult[] | null;
  markdown: string | null;
  error: string | null;
}


