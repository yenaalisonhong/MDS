#!/bin/bash

# 백엔드 서버 시작 스크립트

echo "백엔드 서버를 시작합니다..."

# 현재 디렉토리로 이동
cd "$(dirname "$0")"

# 가상환경 활성화 (있는 경우)
if [ -d "../venv" ]; then
    echo "가상환경을 활성화합니다..."
    source ../venv/bin/activate
elif [ -d "venv" ]; then
    echo "가상환경을 활성화합니다..."
    source venv/bin/activate
fi

# 의존성 확인
echo "의존성을 확인합니다..."
python3 -m pip list | grep -E "(fastapi|uvicorn)" > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "필수 패키지가 설치되지 않았습니다. 설치합니다..."
    python3 -m pip install -r requirements.txt
fi

# 서버 시작
echo "서버를 시작합니다 (포트 8000)..."
python3 main.py

