/**
 * KOSIS (한국통계청 통계정보서비스) API 클라이언트
 * 
 * KOSIS API 문서: https://kosis.kr/openapi/
 */

const KOSIS_API_BASE_URL = 'https://kosis.kr/openapi/statisticsAPI.do';

export interface KosisApiParams {
  method: string;
  format?: 'json' | 'xml';
  jsonVD?: string;
  listVD?: string;
  orgId?: string;
  tblId?: string;
  prdSe?: string;
  startPrdDe?: string;
  endPrdDe?: string;
  loadGubun?: string;
  itmId?: string;
  objL1?: string;
  objL2?: string;
  objL3?: string;
  objL4?: string;
  objL5?: string;
  objL6?: string;
  objL7?: string;
  objL8?: string;
  [key: string]: string | undefined;
}

export interface KosisApiResponse {
  StatisticSearch?: {
    row?: any[];
    list_total_count?: number;
    RESULT?: {
      CODE?: string;
      MESSAGE?: string;
    };
  };
}

/**
 * KOSIS API 키를 가져옵니다.
 */
export function getKosisApiKey(): string {
  const apiKey = import.meta.env.VITE_KOSIS_API_KEY;
  if (!apiKey) {
    throw new Error('KOSIS API 키가 설정되지 않았습니다. .env 파일에 VITE_KOSIS_API_KEY를 설정해주세요.');
  }
  return apiKey;
}

/**
 * KOSIS API를 호출합니다.
 * 
 * @param params API 파라미터
 * @returns API 응답 데이터
 */
export async function callKosisApi(params: KosisApiParams): Promise<KosisApiResponse> {
  const apiKey = getKosisApiKey();
  
  const queryParams = new URLSearchParams({
    ...params,
    apiKey,
    format: params.format || 'json',
  });

  const url = `${KOSIS_API_BASE_URL}?${queryParams.toString()}`;

  try {
    const response = await fetch(url);
    
    if (!response.ok) {
      throw new Error(`KOSIS API 호출 실패: ${response.status} ${response.statusText}`);
    }

    const data = await response.json();
    
    // API 오류 체크
    if (data.StatisticSearch?.RESULT?.CODE && data.StatisticSearch.RESULT.CODE !== 'INFO-000') {
      throw new Error(
        `KOSIS API 오류: ${data.StatisticSearch.RESULT.CODE} - ${data.StatisticSearch.RESULT.MESSAGE || '알 수 없는 오류'}`
      );
    }

    return data;
  } catch (error) {
    if (error instanceof Error) {
      throw error;
    }
    throw new Error('KOSIS API 호출 중 알 수 없는 오류가 발생했습니다.');
  }
}

/**
 * 통계표 목록을 조회합니다.
 * 
 * @param orgId 기관 ID (예: '101')
 * @param format 응답 형식 ('json' 또는 'xml')
 * @returns 통계표 목록
 */
export async function getStatisticList(orgId: string, format: 'json' | 'xml' = 'json') {
  return callKosisApi({
    method: 'getList',
    format,
    orgId,
  });
}

/**
 * 통계 데이터를 조회합니다.
 * 
 * @param params 통계 조회 파라미터
 * @returns 통계 데이터
 */
export async function getStatisticData(params: {
  orgId: string;
  tblId: string;
  prdSe?: string;
  startPrdDe?: string;
  endPrdDe?: string;
  itmId?: string;
  objL1?: string;
  objL2?: string;
  objL3?: string;
  objL4?: string;
  objL5?: string;
  objL6?: string;
  objL7?: string;
  objL8?: string;
  format?: 'json' | 'xml';
}) {
  return callKosisApi({
    method: 'getData',
    format: params.format || 'json',
    orgId: params.orgId,
    tblId: params.tblId,
    prdSe: params.prdSe,
    startPrdDe: params.startPrdDe,
    endPrdDe: params.endPrdDe,
    itmId: params.itmId,
    objL1: params.objL1,
    objL2: params.objL2,
    objL3: params.objL3,
    objL4: params.objL4,
    objL5: params.objL5,
    objL6: params.objL6,
    objL7: params.objL7,
    objL8: params.objL8,
  });
}


