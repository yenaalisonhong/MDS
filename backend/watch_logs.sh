#!/bin/bash

# 디버깅 로그 모니터링 스크립트

echo "🔍 백엔드 서버 로그를 모니터링합니다..."
echo "엑셀 파일을 업로드하면 여기에 상세한 디버깅 정보가 나타납니다."
echo "================================================"
echo ""

cd "$(dirname "$0")"

# 실시간 로그 보기
tail -f server.log | grep --line-buffered -E "DEBUG|ERROR|WARNING|광공업|수출|고용률|소비자물가|시트|추출|요약" || tail -f server.log


