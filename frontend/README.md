# 통계청 데이터 분석 도구

엑셀 파일을 업로드하여 데이터를 분석하고 보도자료를 자동으로 생성하는 웹 애플리케이션입니다.

## 기능

1. **엑셀 파일 업로드**: .xlsx, .xls 형식의 파일을 드래그 앤 드롭 또는 파일 선택으로 업로드
2. **데이터 분석**: 업로드된 데이터에서 가장 중요한 정보 5가지를 자동으로 추출
3. **시각화**: 각 정보를 적절한 차트(선 그래프, 막대 그래프, 파이 차트, 영역 그래프)로 표시
4. **보도자료 생성**: 분석 결과를 바탕으로 마크다운 형식의 보도자료 자동 생성

## 기술 스택

- **Frontend**: React 18 + TypeScript
- **빌드 도구**: Vite
- **차트 라이브러리**: Recharts
- **마크다운**: react-markdown
- **스타일링**: CSS Modules

## 설치 및 실행

### 1. 의존성 설치

```bash
npm install
```

### 2. 개발 서버 실행

```bash
npm run dev
```

개발 서버가 `http://localhost:3000`에서 실행됩니다.

### 3. 빌드

```bash
npm run build
```

## 프로젝트 구조

```
src/
├── components/          # React 컴포넌트
│   ├── FileUpload.tsx   # 파일 업로드 컴포넌트
│   ├── AnalysisResults.tsx  # 분석 결과 표시 컴포넌트
│   ├── ChartDisplay.tsx     # 차트 표시 컴포넌트
│   └── MarkdownViewer.tsx   # 마크다운 뷰어 컴포넌트
├── types/               # TypeScript 타입 정의
│   └── index.ts
├── App.tsx              # 메인 앱 컴포넌트
├── App.css              # 앱 스타일
├── main.tsx             # 진입점
└── index.css            # 전역 스타일
```

## API 연동

프론트엔드는 `/api/upload` 엔드포인트로 POST 요청을 보냅니다.

### 요청 형식

```
POST /api/upload
Content-Type: multipart/form-data

file: [엑셀 파일]
```

### 응답 형식

```json
{
  "success": true,
  "message": "분석 완료",
  "analysisResults": [
    {
      "id": 1,
      "title": "분석 제목",
      "description": "상세 설명",
      "chartType": "line",
      "chartData": {
        "labels": ["2022", "2023", "2024"],
        "datasets": [
          {
            "label": "데이터셋",
            "data": [100, 120, 150]
          }
        ]
      },
      "insights": ["인사이트 1", "인사이트 2"]
    }
  ],
  "markdown": "# 보도자료 마크다운 내용"
}
```

## 개발 참고사항

- 백엔드 API 서버는 `http://localhost:8000`에서 실행되어야 합니다.
- Vite의 프록시 설정으로 `/api` 요청이 백엔드로 전달됩니다.

