# KOSIS API 설정 가이드

## 환경 변수 설정

프로젝트 루트 디렉토리에 `.env` 파일을 생성하고 다음 내용을 추가하세요:

```
VITE_KOSIS_API_KEY=ZTE3ZDRkYjllODYwMTgwMGNhZTY0ZjVkOTg2ZWVjZWM=
```

## 사용 방법

### 기본 사용

```typescript
import { getStatisticData, getStatisticList } from './services/kosisApi';

// 통계표 목록 조회
const list = await getStatisticList('101'); // 기관 ID: 101 (통계청)

// 통계 데이터 조회
const data = await getStatisticData({
  orgId: '101',
  tblId: 'DT_1B04005N', // 통계표 ID
  prdSe: 'M', // 기간구분 (M: 월, Q: 분기, Y: 연)
  startPrdDe: '202201', // 시작기간
  endPrdDe: '202312', // 종료기간
});
```

### API 파라미터 설명

- `orgId`: 기관 ID (예: '101' = 통계청)
- `tblId`: 통계표 ID
- `prdSe`: 기간구분 (M: 월, Q: 분기, Y: 연, H: 반기)
- `startPrdDe`: 시작기간 (YYYYMM 형식)
- `endPrdDe`: 종료기간 (YYYYMM 형식)
- `itmId`: 항목 ID
- `objL1` ~ `objL8`: 분류 항목 레벨 1~8

## 참고 자료

- [KOSIS API 문서](https://kosis.kr/openapi/)
- [KOSIS 통계표 목록](https://kosis.kr/statisticsList/statisticsListIndex.do)


