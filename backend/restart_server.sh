#!/bin/bash

# 백엔드 서버 재시작 스크립트

echo "포트 8000을 사용 중인 프로세스를 종료합니다..."
lsof -ti:8000 | xargs kill -9 2>/dev/null
sleep 2

echo "백엔드 서버를 시작합니다..."
cd "$(dirname "$0")"

# 가상환경 활성화
if [ -d "../venv" ]; then
    source ../venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# 서버 시작 (로그 파일에 출력)
python -m uvicorn main:app --host 0.0.0.0 --port 8000 --reload > server.log 2>&1 &

echo "백엔드 서버가 시작되었습니다."
echo "로그를 보려면: tail -f server.log"
echo "프로세스 확인: lsof -ti:8000"


