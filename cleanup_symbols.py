"""
네모(□)와 동그라미(◦) 3개씩 나오는 것을 정리하는 스크립트
"""
import re
from pathlib import Path

def cleanup_symbols(input_path: str, output_path: str = None):
    """
    파일 내의 모든 □□□와 ◦◦◦를 정리합니다.
    """
    if output_path is None:
        output_path = input_path
    
    with open(input_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 네모 3개를 불릿 포인트로 변경
    content = re.sub(r'□□□', '•', content)
    
    # 동그라미 3개를 동그라미 하나로 변경
    content = re.sub(r'◦◦◦', '◦', content)
    
    # 네모 3개 (다른 유니코드)도 처리
    content = re.sub(r'▢▢▢', '•', content)
    
    # 결과 저장
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"심볼 정리 완료: {output_path}")
    return output_path

if __name__ == "__main__":
    input_file = "2025년_3분기_지역경제동향_보도자료_parsed.md"
    cleanup_symbols(input_file)



