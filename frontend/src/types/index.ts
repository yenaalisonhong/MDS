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
  analysisSummary?: string;
  fullPressRelease?: string;
  markdown?: string; // 기존 호환성을 위해 유지
}

export interface RegionalSummaryData {
  name: string;
  manufacturing: number | null;
  service: number | null;
  retail: number | null;
  export: number | null;
  employment: number | null;
  price: number | null;
}

export interface ExcelStructureAnalysis {
  success: boolean;
  message: string;
  analysis: {
    filename: string;
    total_sheets: number;
    all_sheets: string[];
    matched_indicators: Array<{
      indicator: string;
      sheet_name: string;
      keywords: string[];
    }>;
    unmatched_sheets: string[];
  };
}

export interface RegionalSummaryResponse {
  success: boolean;
  message: string;
  summary_text?: string;
  quarter?: string;  // 예: "2025년 2/4분기"
  data: {
    regions: RegionalSummaryData[];
    national?: {
      manufacturing?: number | null;
      service?: number | null;
      retail?: number | null;
      export?: number | null;
      employment?: number | null;
      price?: number | null;
    };
  };
}

export interface AppState {
  file: File | null;
  isUploading: boolean;
  analysisResults: AnalysisResult[] | null;
  analysisSummary: string | null;
  fullPressRelease: string | null;
  markdown: string | null; // 기존 호환성을 위해 유지
  regionalSummary: RegionalSummaryResponse | null;
  error: string | null;
}

