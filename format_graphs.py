"""
그래프 섹션을 데이터 형식으로 변환하는 스크립트
"""
import re
from pathlib import Path

def parse_graph_section(lines, start_idx):
    """
    그래프 섹션을 파싱하여 데이터 형식으로 변환합니다.
    
    Returns:
        (converted_text, end_idx): 변환된 텍스트와 다음 인덱스
    """
    if start_idx >= len(lines):
        return None, start_idx
    
    # 제목 찾기
    title_line = lines[start_idx].strip()
    if not title_line.startswith('<') or '지수' not in title_line:
        return None, start_idx
    
    # 제목 정리
    title = title_line.replace('<', '').replace('>', '').strip()
    
    result_lines = [f"<{title}>", ""]
    
    idx = start_idx + 1
    unit_line = None
    all_numbers = []  # 모든 숫자 (순서대로)
    regions_line = None
    
    # 단위 줄 찾기
    while idx < len(lines):
        line = lines[idx].strip()
        
        # 단위 줄 찾기
        if '[' in line and ']' in line and ('증감률' in line or '등락률' in line):
            # 단위 줄에서 숫자 제거 (예: "20 [전년동분기대비증감률(%)]" -> "[전년동분기대비증감률(%)]")
            unit_line = re.sub(r'^\d+\s*', '', line)
            idx += 1
            break
        
        idx += 1
    
    # 숫자들 수집 (단위 줄 다음부터 지역명 줄 전까지)
    # 모든 숫자를 순서대로 수집
    while idx < len(lines):
        line = lines[idx].strip()
        
        # 지역명 줄 찾기 (여러 지역명이 한 줄에 있는 경우)
        if any(region in line for region in ['전국', '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주']):
            regions_line = line
            idx += 1
            break
        
        # 숫자 추출 (소수점 포함, 음수 포함)
        # 줄의 모든 숫자를 순서대로 추출
        numbers_in_line = re.findall(r'-?\d+\.?\d*', line)
        for num_str in numbers_in_line:
            num = float(num_str)
            # 단위 숫자가 아닌 경우만 추가 (보통 -100 ~ 100 사이의 값, 0 제외)
            # 단, 10의 배수는 단위 숫자일 가능성이 높으므로 제외
            if -100 <= num <= 100 and num != 0 and (num % 10 != 0 or num == 0):
                all_numbers.append(num_str)
        
        idx += 1
    
    # 단위 추가
    if unit_line:
        # 단위 정리
        unit_clean = unit_line.replace('[', '').replace(']', '').strip()
        result_lines.append(f"[{unit_clean}]")
        result_lines.append("")
    
    # 지역명과 숫자 매칭
    if regions_line and all_numbers:
        regions = regions_line.split()
        # 지역명 필터링 (숫자가 아닌 것들만)
        regions = [r for r in regions if not re.match(r'^-?\d+\.?\d*$', r)]
        
        # 텍스트에서 각 지역의 숫자를 찾기 (이전 줄들에서)
        # 그래프 섹션 이전의 텍스트에서 지역명과 숫자 매칭 정보 찾기
        region_numbers = {}
        
        # 이전 몇 줄에서 지역명(숫자) 패턴 찾기 (더 넓은 범위)
        search_start = max(0, start_idx - 20)
        search_text = ' '.join([lines[i].strip() for i in range(search_start, start_idx)])
        
        # 각 지역명에 대해 텍스트에서 숫자 찾기
        for region in regions:
            # 지역명(숫자) 패턴 찾기 - 여러 패턴 시도
            patterns = [
                rf'{re.escape(region)}\s*\((-?\d+\.?\d*)\)',  # 지역명(숫자)
                rf'{re.escape(region)}\s*\((-?\d+\.?\d*)%\)',  # 지역명(숫자%)
                rf'{re.escape(region)}\s*\((-?\d+\.?\d*)%p\)',  # 지역명(숫자%p)
            ]
            
            found = False
            for pattern in patterns:
                match = re.search(pattern, search_text)
                if match:
                    region_numbers[region] = match.group(1)
                    found = True
                    break
            
            # 전국인 경우 "전년동분기대비 X% 증가/감소" 패턴도 찾기
            if not found and region == '전국':
                pattern = r'전년동분기대비\s+(-?\d+\.?\d*)%'
                match = re.search(pattern, search_text)
                if match:
                    region_numbers[region] = match.group(1)
                    found = True
            
            if not found:
                # 패턴이 없으면 빈 값
                region_numbers[region] = ""
        
        # 텍스트에서 찾지 못한 지역들은 숫자 목록에서 할당
        # 숫자들을 내림차순 정렬
        sorted_numbers = sorted([float(n) for n in all_numbers], reverse=True)
        sorted_numbers_str = []
        for n in sorted_numbers:
            # 소수점이 있거나 음수인 경우 그대로, 아니면 정수로
            if '.' in str(n) or n < 0:
                sorted_numbers_str.append(str(n))
            else:
                sorted_numbers_str.append(str(int(n)))
        
        # 이미 할당된 숫자 제외
        assigned_numbers = set(region_numbers.values())
        available_numbers = [n for n in sorted_numbers_str if n not in assigned_numbers]
        
        # 숫자가 없는 지역에 할당
        for region in regions:
            if not region_numbers.get(region):
                if available_numbers:
                    region_numbers[region] = available_numbers.pop(0)
        
        # 결과 출력 (지역명 순서대로)
        for region in regions:
            number = region_numbers.get(region, "")
            if number:
                result_lines.append(f"{region} {number}")
    
    result_lines.append("")
    result_lines.append("")
    
    return "\n".join(result_lines), idx

def format_graphs_in_file(input_path: str, output_path: str = None):
    """
    파일 내의 모든 그래프 섹션을 데이터 형식으로 변환합니다.
    """
    if output_path is None:
        output_path = input_path.replace('.md', '_formatted.md')
    
    with open(input_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    result_lines = []
    i = 0
    
    while i < len(lines):
        line = lines[i]
        
        # 그래프 섹션 시작 확인
        if '<' in line and '지수' in line and '>' in line:
            converted, new_idx = parse_graph_section(lines, i)
            if converted:
                result_lines.append(converted)
                i = new_idx
                continue
        
        result_lines.append(line)
        i += 1
    
    # 결과 저장
    with open(output_path, 'w', encoding='utf-8') as f:
        f.writelines(result_lines)
    
    print(f"그래프 변환 완료: {output_path}")
    return output_path

if __name__ == "__main__":
    input_file = "2025년_3분기_지역경제동향_보도자료_parsed.md"
    format_graphs_in_file(input_file)

