"""
시도별 주요지표 그래프를 데이터 형식으로 변환하는 스크립트
"""
import re
from pathlib import Path

def parse_regional_graph_block(lines, header_idx, unit_idx, date_idx):
    """
    하나의 그래프 블록을 파싱합니다.
    """
    # 헤더에서 지표명 추출
    header_line = lines[header_idx].strip()
    
    # 지표명과 단위 추출
    indicators = []
    units = []
    
    # [전년동분기대비 증감률] 패턴 찾기
    unit_pattern = r'\[([^\]]+)\]'
    unit_matches = re.findall(unit_pattern, header_line)
    
    # 지표명 추출 (단위 제거)
    indicator_text = re.sub(r'\[[^\]]+\]', '', header_line)
    indicator_parts = [p.strip() for p in indicator_text.split() if p.strip()]
    
    # 단위 줄에서 지역명과 단위 타입 추출
    unit_line = lines[unit_idx].strip()
    unit_types = re.findall(r'\(([^)]+)\)', unit_line)
    region_names = re.findall(r'(전국|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)', unit_line)
    
    # 날짜 줄에서 연도 추출 (마지막 연도 사용)
    date_line = lines[date_idx].strip()
    year_matches = re.findall(r"'(\d+)\.3/4", date_line)
    quarter_info = ""
    if year_matches:
        # 마지막 연도 사용 (가장 최근 분기)
        year = year_matches[-1]
        quarter_info = f"20{year} 3/4"
    
    # 숫자들 수집 (단위 줄 다음부터 날짜 줄 전까지)
    numbers = []
    for i in range(unit_idx + 1, date_idx):
        line = lines[i].strip()
        if not line:
            continue
        # 숫자 추출 (단위 숫자 제외)
        line_numbers = re.findall(r'-?\d+\.?\d*', line)
        for num_str in line_numbers:
            num = float(num_str)
            # 단위 숫자가 아닌 경우만 추가 (-100 ~ 100 사이, 10의 배수 제외)
            if -100 <= num <= 100 and (num % 10 != 0 or num == 0):
                numbers.append(num_str)
    
    # 결과 생성
    result = []
    
    # 각 지표별로 처리
    for i, indicator in enumerate(indicator_parts):
        if not indicator or indicator in ['(%)', '(%p)']:
            continue
        
        # 제목
        if quarter_info:
            title = f"{indicator} {quarter_info}"
        else:
            title = indicator
        result.append(title)
        result.append("")
        
        # 단위
        if i < len(unit_matches):
            unit_text = unit_matches[i]
            unit_clean = unit_text.replace('전년동분기대비', '').strip()
            if not unit_clean:
                unit_clean = "전년동분기대비 증감률"
        else:
            unit_clean = "전년동분기대비 증감률"
        
        # 단위 타입
        unit_type = ""
        if i < len(unit_types):
            unit_type = f" ({unit_types[i]})"
        
        result.append(f"[{unit_clean}]{unit_type}")
        result.append("")
        
        # 지역별 숫자 매칭
        # 각 지표마다 2개의 지역(전국, 시도)이 있으므로, 숫자들을 2개씩 할당
        if numbers and len(region_names) >= 2:
            # 숫자들을 내림차순 정렬
            sorted_numbers = sorted([float(n) for n in numbers], reverse=True)
            sorted_numbers_str = []
            for n in sorted_numbers:
                if '.' in str(n) or n < 0:
                    sorted_numbers_str.append(str(n))
                else:
                    sorted_numbers_str.append(str(int(n)))
            
            # 각 지표별로 2개의 숫자 할당
            num_per_indicator = len(numbers) // len(indicator_parts) if len(indicator_parts) > 0 else len(numbers)
            start_idx = i * num_per_indicator if num_per_indicator > 0 else 0
            
            # 전국과 시도에 각각 숫자 할당
            if start_idx < len(sorted_numbers_str):
                result.append(f"{region_names[0]} {sorted_numbers_str[start_idx]}")
            if start_idx + 1 < len(sorted_numbers_str):
                result.append(f"{region_names[1]} {sorted_numbers_str[start_idx + 1]}")
        
        result.append("")
        result.append("")
    
    return "\n".join(result)

def format_regional_graphs_in_file(input_path: str, output_path: str = None):
    """
    파일 내의 모든 시도별 주요지표 그래프를 데이터 형식으로 변환합니다.
    """
    if output_path is None:
        output_path = input_path
    
    with open(input_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    result_lines = []
    i = 0
    
    while i < len(lines):
        line = lines[i]
        
        # 시도별 주요지표 섹션 시작 확인
        if '《' in line and '주요지표' in line:
            result_lines.append(line)
            i += 1
            
            # 그래프 블록 찾기
            header_idx = None
            unit_idx = None
            date_idx = None
            
            while i < len(lines):
                current_line = lines[i].strip()
                
                # 새로운 섹션 시작 확인
                if current_line.startswith('## 페이지') or (current_line.startswith('《') and '주요지표' in current_line):
                    break
                
                # 표 시작 확인
                if '주 요 지 표' in current_line or '주요 지표' in current_line:
                    # 그래프 블록이 완성되었으면 처리
                    if header_idx is not None and unit_idx is not None and date_idx is not None:
                        converted = parse_regional_graph_block(lines, header_idx, unit_idx, date_idx)
                        if converted:
                            result_lines.append(converted)
                        header_idx = None
                        unit_idx = None
                    result_lines.append(line)
                    i += 1
                    continue
                
                # 그래프 헤더 찾기
                if '[' in current_line and ('증감률' in current_line or '등락률' in current_line):
                    # 이전 그래프 블록 처리
                    if header_idx is not None and unit_idx is not None and date_idx is not None:
                        converted = parse_regional_graph_block(lines, header_idx, unit_idx, date_idx)
                        if converted:
                            result_lines.append(converted)
                    header_idx = i
                    i += 1
                    continue
                
                # 단위 줄 찾기
                if header_idx is not None and unit_idx is None and ('(%)' in current_line or '(%p)' in current_line) and any(region in current_line for region in ['전국', '서울', '부산']):
                    unit_idx = i
                    i += 1
                    continue
                
                # 날짜 줄 찾기
                if unit_idx is not None and ("'23.3/4" in current_line or "'24.3/4" in current_line or "'25.3/4" in current_line):
                    date_idx = i
                    # 그래프 블록 처리
                    converted = parse_regional_graph_block(lines, header_idx, unit_idx, date_idx)
                    if converted:
                        result_lines.append(converted)
                    header_idx = None
                    unit_idx = None
                    date_idx = None
                    i += 1
                    continue
                
                # 일반 텍스트는 그대로 추가
                if header_idx is None:
                    result_lines.append(line)
                
                i += 1
            
            continue
        
        result_lines.append(line)
        i += 1
    
    # 결과 저장
    with open(output_path, 'w', encoding='utf-8') as f:
        f.writelines(result_lines)
    
    print(f"시도별 그래프 변환 완료: {output_path}")
    return output_path

if __name__ == "__main__":
    input_file = "2025년_3분기_지역경제동향_보도자료_parsed.md"
    format_regional_graphs_in_file(input_file)
