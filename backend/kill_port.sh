#!/bin/bash
# 포트 8000을 사용하는 프로세스를 종료하는 스크립트

echo "포트 8000을 사용하는 프로세스를 찾는 중..."

# 포트 8000을 사용하는 프로세스 PID 찾기
PID=$(lsof -ti :8000)

if [ -z "$PID" ]; then
    echo "포트 8000을 사용하는 프로세스가 없습니다."
else
    echo "포트 8000을 사용하는 프로세스(PID: $PID)를 종료합니다..."
    kill -9 $PID 2>/dev/null
    echo "✅ 프로세스 종료 완료"
fi

# python3 main.py 프로세스도 종료
pkill -f "python3 main.py" 2>/dev/null

sleep 1

# 확인
if lsof -i :8000 > /dev/null 2>&1; then
    echo "⚠️  포트 8000이 여전히 사용 중입니다."
else
    echo "✅ 포트 8000이 이제 비어있습니다."
fi



