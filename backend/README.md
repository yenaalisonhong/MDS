# 지역경제동향 보도자료 생성 API

FastAPI 기반의 백엔드 서버로, 엑셀 파일을 업로드하여 데이터를 분석하고 보도자료를 자동으로 생성합니다.

## 시작하기

### 1. 의존성 설치

```bash
# 가상환경 활성화 (권장)
source ../venv/bin/activate  # macOS/Linux
# 또는
venv\Scripts\activate        # Windows

# 패키지 설치
pip install -r requirements.txt
```

### 2. 서버 실행

#### 방법 1: 스크립트 사용 (권장)
```bash
./start_server.sh
```

#### 방법 2: 직접 실행
```bash
python3 main.py
```

서버는 `http://localhost:8000`에서 실행됩니다.

### 3. 서버 확인

브라우저에서 `http://localhost:8000`에 접속하거나:
```bash
curl http://localhost:8000/
```

## API 엔드포인트

### POST /api/upload

엑셀 파일을 업로드하고 분석합니다.

**요청:**
- `file`: 엑셀 파일 (.xlsx, .xls)
- `use_template`: 템플릿 사용 여부 (선택, 기본값: false)

**응답:**
```json
{
  "success": true,
  "message": "분석 완료",
  "analysisResults": [...],
  "markdown": "...",
  "used_template": false
}
```

## 기능

- 다양한 엑셀 파일 형식 자동 인식
- 중요한 분석 결과 5개 추출
- OCR PDF 형식에 맞춘 보도자료 생성
- 전기대비, 전년동기대비 등 다양한 지표 분석

## 문제 해결

### 백엔드 서버에 연결할 수 없는 경우

1. 서버가 실행 중인지 확인:
   ```bash
   lsof -i :8000  # macOS/Linux
   netstat -ano | findstr :8000  # Windows
   ```

2. 의존성 설치 확인:
   ```bash
   pip list | grep -E "(fastapi|uvicorn|pandas)"
   ```

3. 포트 충돌 확인:
   - 다른 애플리케이션이 8000 포트를 사용 중인지 확인
   - 필요시 `main.py`의 포트 번호를 변경 (현재 8000)
   - 프론트엔드는 3000 포트에서 실행되며, `/api` 요청은 자동으로 백엔드(8000)로 프록시됩니다
