"""
시도별 주요지표 그래프를 데이터 형식으로 변환하는 스크립트 (개선 버전)
"""
import re
from pathlib import Path

def format_regional_graphs_in_file(input_path: str, output_path: str = None):
    """
    파일 내의 모든 시도별 주요지표 그래프를 데이터 형식으로 변환합니다.
    """
    if output_path is None:
        output_path = input_path
    
    with open(input_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 시도별 주요지표 그래프 패턴 찾기
    # 패턴: 《 시도명 주요지표 》 다음에 그래프들이 나옴
    pattern = r'(《\s*[^》]+\s*주요지표\s*》)\n((?:[^\n]*\[[^\]]*증감률[^\]]*\][^\n]*\n\([^)]+\)\s+[^\n]+\n(?:[^\n]*\n)*?\'[0-9]+\.3/4[^\n]*\n)+)'
    
    def replace_graph_block(match):
        header = match.group(1)
        graph_block = match.group(2)
        
        lines = graph_block.split('\n')
        result = [header, ""]
        
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            
            # 그래프 헤더 찾기
            if '[' in line and ('증감률' in line or '등락률' in line):
                # 지표명 추출
                indicator_text = re.sub(r'\[[^\]]+\]', '', line)
                # "수출" 같은 단독 단어도 지표명으로 인식
                indicators = [p.strip() for p in indicator_text.split() if p.strip()]
                
                # 단위 줄 찾기
                if i + 1 < len(lines):
                    unit_line = lines[i + 1].strip()
                    unit_types = re.findall(r'\(([^)]+)\)', unit_line)
                    region_names = re.findall(r'(전국|서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)', unit_line)
                    
                    # 숫자들 수집 (그래프에서 읽는 순서대로)
                    numbers = []
                    date_line = None
                    date_idx = None
                    
                    j = i + 2
                    while j < len(lines):
                        current_line = lines[j].strip()
                        
                        # 날짜 줄 찾기
                        if "'23.3/4" in current_line or "'24.3/4" in current_line or "'25.3/4" in current_line:
                            date_line = current_line
                            date_idx = j
                            break
                        
                        # 숫자 추출 (줄의 모든 숫자를 순서대로)
                        line_numbers = re.findall(r'-?\d+\.?\d*', current_line)
                        for num_str in line_numbers:
                            num = float(num_str)
                            # 단위 숫자가 아닌 경우만 추가 (-100 ~ 100 사이, 10의 배수 제외, 0 제외)
                            if -100 <= num <= 100 and num != 0 and (abs(num) < 10 or abs(num) % 10 != 0):
                                numbers.append(num_str)
                        
                        j += 1
                    
                    # 날짜에서 연도 추출
                    quarter_info = ""
                    if date_line:
                        year_matches = re.findall(r"'(\d+)\.3/4", date_line)
                        if year_matches:
                            year = year_matches[-1]  # 마지막 연도 (가장 최근)
                            quarter_info = f"20{year} 3/4"
                    
                    # 표 데이터에서 정확한 숫자 찾기 (그래프 다음에 나오는 표)
                    table_data = {}
                    # date_idx 이후의 줄들에서 표 찾기
                    if date_idx and date_idx + 10 < len(lines):
                        # "주요 지표" 줄 찾기
                        for k in range(date_idx + 1, min(date_idx + 30, len(lines))):
                            if '주요 지표' in lines[k] or '주 요 지 표' in lines[k]:
                                # 다음 줄들에서 데이터 찾기
                                for m in range(k + 2, min(k + 20, len(lines))):
                                    data_line = lines[m].strip()
                                    # 각 지표별로 데이터 찾기
                                    for ind in indicators:
                                        # 지표명이 포함된 줄 찾기
                                        if ind in data_line and ('지수' in data_line or ind == data_line.split()[0]):
                                            # 숫자 추출 (8개 분기 데이터)
                                            nums = re.findall(r'-?\d+\.?\d*', data_line)
                                            if len(nums) >= 8:
                                                table_data[f"{ind}_전국"] = nums[7]  # 마지막 (2025 3/4)
                                        
                                        # 시도 데이터 찾기 - 표에서 시도명이 포함된 줄 찾기
                                        # 시도별 데이터는 별도 줄에 있을 수 있음
                                        if region_names and len(region_names) > 1:
                                            region = region_names[1]  # 시도명
                                            # 시도명이 포함된 줄에서 해당 지표 찾기
                                            if region in data_line:
                                                # 지표명도 확인
                                                for ind_check in indicators:
                                                    if ind_check in data_line or ind_check.replace('생산', '') in data_line:
                                                        nums = re.findall(r'-?\d+\.?\d*', data_line)
                                                        if len(nums) >= 8:
                                                            table_data[f"{ind_check}_{region}"] = nums[7]
                                                            break
                                        
                                        # 시도 데이터 찾기
                                        # 표에서 시도별 데이터는 별도 줄에 있지 않고, 전국 데이터만 있는 경우가 많음
                                        # 그래프에서 읽은 숫자를 사용하되, 표 데이터가 있으면 우선 사용
                                break
                    
                    # 각 지표별로 처리
                    for idx, indicator in enumerate(indicators):
                        if not indicator:
                            continue
                        
                        # 제목
                        if quarter_info:
                            title = f"{indicator} {quarter_info}"
                        else:
                            title = indicator
                        result.append(title)
                        result.append("")
                        
                        # 단위
                        unit_text = "전년동분기대비 증감률"
                        if idx < len(unit_types):
                            unit_type = f" ({unit_types[idx]})"
                        else:
                            unit_type = " (%)"
                        result.append(f"[{unit_text}]{unit_type}")
                        result.append("")
                        
                        # 지역별 숫자
                        if len(region_names) >= 2:
                            # 표 데이터에서 정확한 숫자 찾기
                            national_key = f"{indicator}_전국"
                            regional_key = f"{indicator}_{region_names[1]}"
                            
                            national_value = table_data.get(national_key, "")
                            regional_value = table_data.get(regional_key, "")
                            
                            # 표 데이터가 있으면 사용
                            if national_value:
                                result.append(f"{region_names[0]} {national_value}")
                            else:
                                # 표 데이터가 없으면 그래프에서 읽은 숫자 사용
                                if numbers:
                                    sorted_numbers = sorted([float(n) for n in numbers], reverse=True)
                                    sorted_numbers_str = []
                                    for n in sorted_numbers:
                                        if '.' in str(n) or n < 0:
                                            sorted_numbers_str.append(str(n))
                                        else:
                                            sorted_numbers_str.append(str(int(n)))
                                    
                                    num_per_indicator = len(sorted_numbers_str) // len(indicators) if len(indicators) > 0 else 2
                                    start_idx = idx * num_per_indicator if num_per_indicator > 0 else idx * 2
                                    
                                    if start_idx < len(sorted_numbers_str):
                                        result.append(f"{region_names[0]} {sorted_numbers_str[start_idx]}")
                            
                            if regional_value:
                                result.append(f"{region_names[1]} {regional_value}")
                            else:
                                # 표 데이터가 없으면 그래프에서 읽은 숫자 사용
                                if numbers:
                                    sorted_numbers = sorted([float(n) for n in numbers], reverse=True)
                                    sorted_numbers_str = []
                                    for n in sorted_numbers:
                                        if '.' in str(n) or n < 0:
                                            sorted_numbers_str.append(str(n))
                                        else:
                                            sorted_numbers_str.append(str(int(n)))
                                    
                                    num_per_indicator = len(sorted_numbers_str) // len(indicators) if len(indicators) > 0 else 2
                                    start_idx = idx * num_per_indicator if num_per_indicator > 0 else idx * 2
                                    
                                    if start_idx + 1 < len(sorted_numbers_str):
                                        result.append(f"{region_names[1]} {sorted_numbers_str[start_idx + 1]}")
                        
                        result.append("")
                        result.append("")
                    
                    i = date_idx + 1 if date_idx else j
                    continue
            
            i += 1
        
        return "\n".join(result)
    
    # 패턴 매칭 및 교체
    content = re.sub(pattern, replace_graph_block, content, flags=re.MULTILINE)
    
    # 결과 저장
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print(f"시도별 그래프 변환 완료: {output_path}")
    return output_path

if __name__ == "__main__":
    input_file = "2025년_3분기_지역경제동향_보도자료_parsed.md"
    format_regional_graphs_in_file(input_file)

