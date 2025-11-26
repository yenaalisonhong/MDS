import sys
import re
from pathlib import Path

def create_press_release_template(press_release_text: str) -> str:
    """
    보도자료 텍스트를 받아서 숫자와 숫자 관련 언어만 변수화한 템플릿을 생성합니다.
    
    Args:
        press_release_text: 원본 보도자료 텍스트
        
    Returns:
        변수화된 마크다운 템플릿
    """
    template = press_release_text
    variable_counter = 1
    number_to_var = {}  # 숫자 값 -> 변수명 매핑 (같은 숫자는 같은 변수 사용)
    variable_map = {}  # 변수명 -> 원본 값 매핑 (주석용)
    
    # 숫자 패턴 (정수, 소수, 천단위 구분자, 퍼센트 포함)
    # 예: 123, 123.45, 1,234.56, 12.3% 등
    number_pattern = r'\d{1,3}(?:,\d{3})*(?:\.\d+)?%?'
    
    # 숫자 관련 언어 패턴
    trend_words = {
        '상승': '{{trend_up}}',
        '하락': '{{trend_down}}',
        '증가': '{{trend_up}}',
        '감소': '{{trend_down}}',
        '올라': '{{trend_up}}',
        '내려': '{{trend_down}}',
        '높아': '{{trend_up}}',
        '낮아': '{{trend_down}}',
        '증가세': '{{trend_up}}',
        '감소세': '{{trend_down}}',
        '상승세': '{{trend_up}}',
        '하락세': '{{trend_down}}',
        '늘어': '{{trend_up}}',
        '줄어': '{{trend_down}}',
        '확대': '{{trend_up}}',
        '축소': '{{trend_down}}',
    }
    
    # 숫자 변수화 (같은 숫자는 같은 변수 사용)
    def replace_number(match):
        nonlocal variable_counter
        number_str = match.group(0)
        
        # 이미 변수화된 경우 스킵
        if number_str.startswith('{{') and number_str.endswith('}}'):
            return number_str
        
        # 같은 숫자는 같은 변수 사용
        if number_str in number_to_var:
            return f"{{{{{number_to_var[number_str]}}}}}"
        
        # 새로운 변수 생성
        var_name = f"value_{variable_counter}"
        variable_counter += 1
        number_to_var[number_str] = var_name
        variable_map[var_name] = number_str
        
        return f"{{{{{var_name}}}}}"
    
    # 모든 숫자 패턴을 찾아서 변수화
    template = re.sub(number_pattern, replace_number, template)
    
    # 숫자 관련 언어 변수화
    for word, var_name in trend_words.items():
        # 단어 경계를 고려한 치환 (단독 단어만)
        pattern = r'\b' + re.escape(word) + r'\b'
        template = re.sub(pattern, var_name, template)
    
    # 변수 맵 정보를 주석으로 추가
    if variable_map:
        variable_info = "\n\n<!-- 변수 정보:\n"
        for var_name, original_value in variable_map.items():
            variable_info += f"  {var_name}: {original_value}\n"
        variable_info += "-->\n\n"
        
        # 템플릿 끝에 변수 정보 추가
        template = template + variable_info
    
    return template

if __name__ == "__main__":
    # 텍스트 파일 읽기
    text_file = Path("press_release_text.txt")
    
    if not text_file.exists():
        print(f"오류: {text_file} 파일을 찾을 수 없습니다.", file=sys.stderr)
        sys.exit(1)
    
    with open(text_file, 'r', encoding='utf-8') as f:
        press_release_text = f.read()
    
    # 템플릿 생성
    template = create_press_release_template(press_release_text)
    
    # 마크다운 파일로 저장
    output_file = Path("press_release_template.md")
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(template)
    
    # 변수 개수 추출 (주석에서)
    variable_count = template.count('{{value_')
    print(f"템플릿이 {output_file}에 저장되었습니다.")
    print(f"총 {variable_count}개의 숫자 변수가 생성되었습니다.")

