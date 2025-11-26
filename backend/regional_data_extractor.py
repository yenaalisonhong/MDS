"""
지역경제동향 요약 데이터 추출 모듈

엑셀 파일에서 지역별 전년동분기대비 변화율을 정확히 추출합니다.
"""
import pandas as pd
import numpy as np
from typing import Dict, Any, Optional, List, Tuple
import re


# ==================== 설정: 중앙 관리 ====================

# 지표별 설정 (시트명 매핑)
INDICATOR_CONFIG = {
    '광공업생산': {
        'sheet_keywords': ['광공업생산', '광공업', '제조업', '광공업생산지수', '광업제조업'],
        'column_name': 'manufacturing',
        'display_name': '광공업생산'
    },
    '서비스업생산': {
        'sheet_keywords': ['서비스업생산', '서비스업', '서비스업생산지수'],
        'column_name': 'service',
        'display_name': '서비스업생산'
    },
    '소매판매': {
        'sheet_keywords': ['소매판매', '소비', '소매', '소비(소매', '소비(소매판매)', '소비(소매, 추가)'],
        'column_name': 'retail',
        'display_name': '소매판매'
    },
    '수출': {
        'sheet_keywords': ['수출'],
        'column_name': 'export',
        'display_name': '수출'
    },
    '고용률': {
        'sheet_keywords': ['고용률', '고용(kosis)', '고용'],
        'column_name': 'employment',
        'display_name': '고용률'
    },
    '소비자물가': {
        'sheet_keywords': ['소비자물가', '물가', '지출목적별 물가', '품목성질별 물가'],
        'column_name': 'price',
        'display_name': '소비자물가'
    }
}

# 지역명 리스트
REGION_NAMES = [
    '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
    '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'
]


def clean_text(val) -> str:
    """텍스트 값 정리"""
    if pd.isna(val):
        return ""
    return str(val).replace(' ', '').replace('\n', '').replace('\t', '').strip()


def parse_numeric(val) -> Optional[float]:
    """숫자 값을 파싱합니다. +, %, 쉼표 등을 제거합니다."""
    if pd.isna(val):
        return None
    try:
        if isinstance(val, (int, float)):
            return float(val)
        
        val_str = str(val).strip()
        if not val_str or val_str == '':
            return None
        
        # 부호, 쉼표, 공백, 퍼센트 제거
        val_str = val_str.replace(',', '').replace(' ', '').replace('%', '').replace('+', '').replace('-', '')
        
        # '-'만 있는 경우는 None
        if val_str == '' or val_str == '-':
            return None
        
        # 숫자 변환
        result = float(val_str)
        
        # 원본에 '-'가 있으면 음수
        if isinstance(val, str) and val.strip().startswith('-'):
            result = -abs(result)
        
        return result
    except (ValueError, TypeError):
        return None


def find_region_column(df: pd.DataFrame, index_name: str) -> Optional[int]:
    """
    지역명 열을 찾습니다.
    
    Returns:
        지역명 열 인덱스 또는 None
    """
    max_matches = 0
    best_col = None
    
    for col_idx in range(min(10, len(df.columns))):
        matches = 0
        sample_size = min(50, len(df))
        
        for row_idx in range(sample_size):
            val = clean_text(df.iloc[row_idx, col_idx])
            if not val:
                continue
            
            # 지역명 매칭
            for region in REGION_NAMES:
                if region == val or (len(region) >= 2 and region in val):
                    matches += 1
                    break
            
            # 전국도 포함
            if '전국' in val:
                matches += 1
        
        if matches > max_matches:
            max_matches = matches
            best_col = col_idx
    
    print(f"DEBUG [{index_name}] 지역명 열 찾기: 열={best_col}, 매칭={max_matches}개")
    return best_col if max_matches >= 2 else None


def find_header_row(df: pd.DataFrame, index_name: str) -> int:
    """
    헤더 행(날짜/분기 정보가 있는 행)을 찾습니다.
    
    Returns:
        헤더 행 인덱스
    """
    best_row = 0
    best_score = 0
    
    for row_idx in range(min(20, len(df))):
        score = 0
        row_values = [clean_text(df.iloc[row_idx, col]) for col in range(min(20, len(df.columns)))]
        row_text = ' '.join(row_values)
        
        # 날짜/분기 패턴 점수
        patterns = [
            ('2025', 10), ('2024', 8), ('2023', 6),
            ('3/4', 5), ('4/4', 5), ('2/4', 5), ('1/4', 5),
            ('Q3', 3), ('Q4', 3), ('Q2', 3), ('Q1', 3),
            ('분기', 3)
        ]
        
        for pattern, weight in patterns:
            if pattern in row_text:
                score += weight
        
        # 숫자가 적으면 헤더일 가능성 높음
        numeric_count = sum(1 for v in row_values[:10] if parse_numeric(v) is not None)
        if numeric_count < 3:
            score += 5
        
        if score > best_score:
            best_score = score
            best_row = row_idx
    
    print(f"DEBUG [{index_name}] 헤더 행 찾기: 행={best_row}, 점수={best_score}")
    return best_row


def find_time_columns(df: pd.DataFrame, header_row: int, index_name: str) -> Tuple[Optional[int], Optional[int]]:
    """
    최신 분기 열과 전년동분기 열을 찾습니다.
    
    Returns:
        (latest_col_idx, prev_year_col_idx)
    """
    # 모든 열에서 숫자 데이터 확인
    numeric_cols = []
    for col_idx in range(len(df.columns)):
        numeric_count = 0
        for row_idx in range(header_row + 1, min(header_row + 30, len(df))):
            if parse_numeric(df.iloc[row_idx, col_idx]) is not None:
                numeric_count += 1
        if numeric_count >= 3:
            numeric_cols.append(col_idx)
    
    if len(numeric_cols) < 2:
        print(f"DEBUG [{index_name}] 숫자 열이 부족합니다: {len(numeric_cols)}개")
        return None, None
    
    # 헤더에서 분기 정보 확인
    latest_col = None
    prev_year_col = None
    
    # 1단계: 헤더에서 최신 분기 찾기
    # 우선순위: 2025년 > 2024년 > 2023년
    # 분기 우선순위: 4/4 > 3/4 > 2/4 > 1/4
    # 월별 데이터는 제외 (예: "2025.2", "2025년 2월")
    
    # 먼저 모든 헤더 값 출력 (디버깅)
    print(f"DEBUG [{index_name}] 숫자 열 헤더 샘플 (처음 20개):")
    for i, col_idx in enumerate(numeric_cols[:20]):
        header_val = clean_text(df.iloc[header_row, col_idx])
        print(f"  열 {col_idx}: '{header_val}'")
    
    best_score = 0
    for col_idx in numeric_cols:
        header_val = clean_text(df.iloc[header_row, col_idx])
        if not header_val:
            continue
        
        # 월별 데이터 스킵 (예: "2025.2", "2025년 2월" 등)
        # 단, "2025.2"는 월별, "2025 2/4"는 분기별
        has_dot_month = any(header_val.endswith(f'.{m}') or header_val.endswith(f'.{m}.') for m in range(1, 13))
        has_slash_quarter = any(q in header_val for q in ['/4', '/1', '/2', '/3'])
        has_quarter_kr = '분기' in header_val
        has_quarter_en = any(q in header_val for q in ['Q1', 'Q2', 'Q3', 'Q4'])
        
        # 월별 데이터 판별: 점(.)으로 끝나고 분기 표시가 없으면 월별
        if has_dot_month and not (has_slash_quarter or has_quarter_kr or has_quarter_en):
            continue  # 월별 데이터는 스킵
        
        score = 0
        quarter = None
        
        # 년도 추출 및 점수 (정확한 매칭 우선)
        year_match = None
        for year in ['2025', '2024', '2023', '2022']:
            # 년도가 헤더에 포함되어 있는지 확인
            if year in header_val:
                # "20221/4" 같은 경우를 처리: 년도가 바로 뒤에 분기 정보가 오는 경우
                year_pos = header_val.find(year)
                if year_pos >= 0:
                    after_year_pos = year_pos + len(year)
                    if after_year_pos < len(header_val):
                        after_char = header_val[after_year_pos]
                        # 년도 다음이 숫자(분기)이고, 그 다음이 '/'이면 "20221/4" 형식
                        # 하지만 "20221/4"는 "2022 1/4"를 의미하므로, "2025 2/4" 같은 형식을 우선해야 함
                        if after_char.isdigit() and after_year_pos + 1 < len(header_val) and header_val[after_year_pos + 1] == '/':
                            # "20221/4" 형식: 년도는 매칭하되, 점수를 낮춤 (최신 년도 우선)
                            # "2025 2/4" 형식이 더 높은 점수를 받도록 함
                            if year == '2025':
                                year_match = year  # 2025년은 최신이므로 선택
                            # 2024년 이하는 점수를 낮춤 (다른 년도와 비교 후 선택)
                        # 년도 다음이 공백, 슬래시, 점, 한글 등이면 정확한 년도 매칭
                        elif after_char in [' ', '/', '.', '년', '\n']:
                            year_match = year
                        # 년도로 끝나는 경우
                        elif after_year_pos >= len(header_val):
                            year_match = year
                        # 년도 다음이 숫자가 아니면 매칭
                        elif not after_char.isdigit():
                            year_match = year
                    else:
                        # 년도로 끝나는 경우
                        year_match = year
                    
                    if year_match:
                        if year == '2025':
                            score += 1000
                        elif year == '2024':
                            score += 100
                        elif year == '2023':
                            score += 10
                        break
        
        if not year_match:
            continue  # 년도가 없으면 스킵
        
        # 분기 정보 확인 (우선순위: 4/4 > 3/4 > 2/4 > 1/4)
        # "20221/4" 형식도 처리: 년도 뒤에 바로 분기 숫자가 오는 경우
        quarter = None
        if '/4' in header_val:
            # "20221/4", "2025 2/4" 형식 처리
            if '4/4' in header_val or header_val.endswith('4/4'):
                score += 40
                quarter = 'Q4'
            elif '3/4' in header_val or header_val.endswith('3/4'):
                score += 30
                quarter = 'Q3'
            elif '2/4' in header_val or header_val.endswith('2/4'):
                score += 20
                quarter = 'Q2'
            elif '1/4' in header_val or header_val.endswith('1/4'):
                score += 10
                quarter = 'Q1'
        elif any(q in header_val for q in ['4분기', 'Q4']):
            score += 40
            quarter = 'Q4'
        elif any(q in header_val for q in ['3분기', 'Q3']):
            score += 30
            quarter = 'Q3'
        elif any(q in header_val for q in ['2분기', 'Q2']):
            score += 20
            quarter = 'Q2'
        elif any(q in header_val for q in ['1분기', 'Q1']):
            score += 10
            quarter = 'Q1'
        
        if not quarter:
            # 분기 정보가 없으면 스킵 (월별 데이터일 가능성)
            continue
        
        # 점수가 더 높은 열 선택
        if score > best_score:
            best_score = score
            latest_col = col_idx
            print(f"DEBUG [{index_name}] 최신 분기 열 후보: {col_idx} (헤더: '{header_val}', 점수: {score}, 년도: {year_match}, 분기: {quarter})")
    
    # 2단계: 헤더에서 전년동분기 찾기
    if latest_col is not None:
        latest_header = clean_text(df.iloc[header_row, latest_col])
        # 최신 분기가 어떤 분기인지 확인
        latest_quarter = None
        latest_year = None
        
        # 년도 추출
        for year in ['2025', '2024', '2023', '2022']:
            if year in latest_header:
                latest_year = year
                break
        
        # 분기 추출
        if any(q in latest_header for q in ['4/4', '4분기', 'Q4']):
            latest_quarter = 'Q4'
        elif any(q in latest_header for q in ['3/4', '3분기', 'Q3']):
            latest_quarter = 'Q3'
        elif any(q in latest_header for q in ['2/4', '2분기', 'Q2']):
            latest_quarter = 'Q2'
        elif any(q in latest_header for q in ['1/4', '1분기', 'Q1']):
            latest_quarter = 'Q1'
        
        print(f"DEBUG [{index_name}] 최신 분기 정보: 년도={latest_year}, 분기={latest_quarter}")
        
        # 전년동분기 찾기 (같은 분기, 전년도)
        # 전년도 계산
        if latest_year and latest_quarter:
            try:
                prev_year = str(int(latest_year) - 1)
            except:
                prev_year = None
            
            # 전년도 + 같은 분기 찾기
            best_prev_score = 0
            for col_idx in numeric_cols:
                if col_idx == latest_col:
                    continue
                header_val = clean_text(df.iloc[header_row, col_idx])
                if not header_val:
                    continue
                
                # 월별 데이터 스킵
                if any(pattern in header_val for pattern in ['.1', '.2', '.3', '.4', '.5', '.6', '.7', '.8', '.9', '.10', '.11', '.12']):
                    if '분기' not in header_val and '/4' not in header_val and 'Q' not in header_val:
                        continue
                
                # 전년도 확인
                if prev_year and prev_year in header_val:
                    score = 100
                    # 같은 분기 확인
                    if latest_quarter == 'Q4' and any(q in header_val for q in ['4/4', '4분기', 'Q4']):
                        score += 40
                    elif latest_quarter == 'Q3' and any(q in header_val for q in ['3/4', '3분기', 'Q3']):
                        score += 30
                    elif latest_quarter == 'Q2' and any(q in header_val for q in ['2/4', '2분기', 'Q2']):
                        score += 20
                    elif latest_quarter == 'Q1' and any(q in header_val for q in ['1/4', '1분기', 'Q1']):
                        score += 10
                    else:
                        continue  # 같은 분기가 아니면 스킵
                    
                    if score > best_prev_score:
                        best_prev_score = score
                        prev_year_col = col_idx
                        print(f"DEBUG [{index_name}] 전년동분기 열 후보: {col_idx} (헤더: {header_val}, 점수: {score})")
    
    # 최종 선택 확인
    if latest_col is not None:
        final_header = clean_text(df.iloc[header_row, latest_col])
        print(f"DEBUG [{index_name}] ✅ 최종 선택된 최신 분기 열: {latest_col} (헤더: '{final_header}')")
    
    # 3단계: 헤더에서 못 찾았으면 위치로 추정
    if latest_col is None:
        latest_col = numeric_cols[-1] if numeric_cols else None
        print(f"DEBUG [{index_name}] ⚠️ 최신 분기 열을 헤더에서 찾지 못해 추정: {latest_col} (마지막 숫자 열)")
    
    if prev_year_col is None:
        print(f"DEBUG [{index_name}] 헤더에서 전년동분기를 찾지 못했습니다. 위치 기반 추정 시도...")
        
        if latest_col is not None and len(numeric_cols) >= 2:
            latest_header = clean_text(df.iloc[header_row, latest_col])
            
            # 최신 분기의 위치에서 4개 분기 전 열 찾기 (분기별로 4개 열씩)
            latest_idx = numeric_cols.index(latest_col)
            
            # 4개 분기 전 열 찾기 (분기 데이터 기준)
            if latest_idx >= 4:
                for i in range(1, min(10, latest_idx + 1)):  # 최대 10개 이전까지 확인
                    candidate_idx = latest_idx - i
                    if candidate_idx >= 0:
                        candidate_col = numeric_cols[candidate_idx]
                        candidate_header = clean_text(df.iloc[header_row, candidate_col])
                        
                        # 월별 데이터가 아닌 분기 데이터만 확인
                        is_monthly = any(pattern in candidate_header for pattern in ['.1', '.2', '.3', '.4', '.5', '.6', '.7', '.8', '.9', '.10', '.11', '.12'])
                        is_quarterly = any(q in candidate_header for q in ['/4', '분기', 'Q1', 'Q2', 'Q3', 'Q4'])
                        
                        if not is_monthly or is_quarterly:
                            # 전년도 확인
                            latest_year = None
                            for year in ['2025', '2024', '2023', '2022']:
                                if year in latest_header:
                                    latest_year = year
                                    break
                            
                            if latest_year:
                                try:
                                    prev_year = str(int(latest_year) - 1)
                                    if prev_year in candidate_header:
                                        prev_year_col = candidate_col
                                        print(f"DEBUG [{index_name}] 전년동분기 열 추정: {prev_year_col} (위치: {i}개 전, 헤더: {candidate_header})")
                                        break
                                except:
                                    pass
            
            # 여전히 못 찾았으면 첫 번째 숫자 열 사용
            if prev_year_col is None:
                prev_year_col = numeric_cols[0] if numeric_cols else None
                print(f"DEBUG [{index_name}] 전년동분기 열 추정: {prev_year_col} (첫 숫자 열 - 마지막 수단)")
    
    return latest_col, prev_year_col


def extract_regional_data_improved(
    df: pd.DataFrame,
    sheet_name: str,
    index_name: str,
    debug: bool = True
) -> Optional[Dict[str, float]]:
    """
    개선된 지역별 데이터 추출 함수
    
    Args:
        df: 데이터프레임
        sheet_name: 시트 이름
        index_name: 지표명
        debug: 디버깅 로그 출력 여부
    
    Returns:
        { '서울': -8.6, '부산': -2.1, ..., '전국': 5.8 }
    """
    if debug:
        print(f"\n{'='*60}")
        print(f"DEBUG [{index_name}] 시트 '{sheet_name}' 데이터 추출 시작")
        print(f"{'='*60}")
        print(f"데이터프레임 크기: {df.shape} (행 x 열)")
    
    # 1단계: 지역명 열 찾기
    region_col_idx = find_region_column(df, index_name)
    if region_col_idx is None:
        print(f"ERROR [{index_name}] 지역명 열을 찾을 수 없습니다.")
        return None
    
    # 2단계: 헤더 행 찾기
    header_row_idx = find_header_row(df, index_name)
    
    # 3단계: 샘플 데이터 출력 (서울, 부산, 전국)
    if debug:
        print(f"\nDEBUG [{index_name}] 샘플 데이터 (원본 엑셀):")
        print(f"헤더 행: {header_row_idx}")
        sample_regions = ['서울', '부산', '전국']
        for sample_region in sample_regions:
            found_sample = False
            for row_idx in range(header_row_idx + 1, min(header_row_idx + 30, len(df))):
                region_val = clean_text(df.iloc[row_idx, region_col_idx])
                if sample_region in region_val:
                    row_data = []
                    for col_idx in range(min(10, len(df.columns))):
                        val = df.iloc[row_idx, col_idx]
                        row_data.append(f"{col_idx}:{val}")
                    print(f"  {sample_region} (행 {row_idx}): {' | '.join(row_data[:5])}")
                    found_sample = True
                    break
            if not found_sample:
                print(f"  {sample_region}: 찾을 수 없음")
    
    # 4단계: 최신 분기/전년동분기 열 찾기
    latest_col, prev_year_col = find_time_columns(df, header_row_idx, index_name)
    
    # 시간 열을 찾지 못한 경우 find_time_columns가 None을 반환하므로 그대로 사용
    if latest_col is None or prev_year_col is None:
        print(f"ERROR [{index_name}] 시간 열을 찾을 수 없습니다. (latest={latest_col}, prev={prev_year_col})")
        return None
    
    # 헤더 값 출력
    if debug:
        latest_header = clean_text(df.iloc[header_row_idx, latest_col])
        prev_header = clean_text(df.iloc[header_row_idx, prev_year_col])
        print(f"DEBUG [{index_name}] 선택된 열:")
        print(f"  최신 분기: 열 {latest_col} (헤더: '{latest_header}')")
        print(f"  전년동분기: 열 {prev_year_col} (헤더: '{prev_header}')")
    
    # 5단계: 지역별 데이터 추출
    regional_data = {}
    processed_regions = set()  # 중복 방지
    national_data_found = False  # 전국 데이터 중복 방지
    
    # 분류 열 확인 (예: "순유입인구 수" 등)
    classification_col_idx = None
    if region_col_idx + 1 < len(df.columns):
        sample = [clean_text(df.iloc[i, region_col_idx + 1]) for i in range(min(5, len(df)))]
        if any('분류' in v or '순' in v for v in sample):
            classification_col_idx = region_col_idx + 1
            if debug:
                print(f"DEBUG [{index_name}] 분류 열 발견: {classification_col_idx}")
    
    # 먼저 전국 데이터 찾기 (첫 번째 유효한 전국 행만 사용)
    for row_idx in range(header_row_idx + 1, min(header_row_idx + 100, len(df))):  # 처음 100행만 확인
        if region_col_idx >= len(df.columns):
            break
        
        region_raw = clean_text(df.iloc[row_idx, region_col_idx])
        if not region_raw or '전국' not in region_raw:
            continue
        
        # 분류 열이 있으면 특정 분류만 선택 (예: '계', '총계', '합계')
        if classification_col_idx is not None:
            classification = clean_text(df.iloc[row_idx, classification_col_idx])
            # 분류가 특정 값('계', '총계', '합계', 빈값 등)이거나 숫자/코드가 아닌 경우만
            if classification and classification not in ['계', '총계', '합계', ''] and not classification.replace('.', '').replace('-', '').isdigit():
                continue  # 특정 분류가 있는 전국 행은 스킵 (예: '순유입인구 수' 등)
        
        latest_val = parse_numeric(df.iloc[row_idx, latest_col])
        prev_val = parse_numeric(df.iloc[row_idx, prev_year_col])
        
        if debug:
            print(f"DEBUG [{index_name}] 전국 후보: 행{row_idx}, 지역명='{region_raw}', 분류='{clean_text(df.iloc[row_idx, classification_col_idx]) if classification_col_idx else None}', 최신={latest_val}, 전년={prev_val}")
        
        if latest_val is not None and prev_val is not None and prev_val != 0:
            change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
            regional_data['전국'] = change_rate
            national_data_found = True
            if debug:
                print(f"DEBUG [{index_name}] ✅ 전국 데이터 선택: 행{row_idx}, {change_rate:.2f}% = ({latest_val} - {prev_val}) / {abs(prev_val)} * 100")
            break  # 첫 번째 유효한 전국 데이터만 사용
    
    # 전국 데이터를 찾지 못했으면 마지막 시도 (더 넓은 범위)
    if not national_data_found:
        for row_idx in range(header_row_idx + 1, len(df)):
            if region_col_idx >= len(df.columns):
                break
            
            region_raw = clean_text(df.iloc[row_idx, region_col_idx])
            if not region_raw or '전국' not in region_raw:
                continue
            
            latest_val = parse_numeric(df.iloc[row_idx, latest_col])
            prev_val = parse_numeric(df.iloc[row_idx, prev_year_col])
            
            if latest_val is not None and prev_val is not None and prev_val != 0:
                change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                regional_data['전국'] = change_rate
                if debug:
                    print(f"DEBUG [{index_name}] ✅ 전국 데이터 선택 (후보): 행{row_idx}, {change_rate:.2f}%")
                break
    
    # 이제 지역별 데이터 추출 (전국 제외)
    for row_idx in range(header_row_idx + 1, len(df)):
        if region_col_idx >= len(df.columns):
            break
        
        # 지역명 읽기
        region_raw = clean_text(df.iloc[row_idx, region_col_idx])
        if not region_raw or region_raw in ['-', '합계', '소계', '', 'nan', '코드', '지역']:
            continue
        
        # 전국 데이터는 이미 처리했으므로 스킵
        if '전국' in region_raw:
            continue
        
        # 시도명 매칭
        matched_region = None
        for region in REGION_NAMES:
            # 정확한 일치
            if region == region_raw:
                matched_region = region
                break
            # 부분 일치 (공백 제거 후)
            elif region in region_raw.replace(' ', ''):
                matched_region = region
                break
        
        if not matched_region:
            continue
        
        # 중복 방지 (같은 지역의 첫 번째 행만 사용)
        if matched_region in processed_regions:
            continue
        
        # 분류가 있는 경우, 첫 번째 분류만 사용
        if classification_col_idx is not None:
            classification = clean_text(df.iloc[row_idx, classification_col_idx])
            # 특정 분류만 사용하거나, 첫 번째 분류만 사용
            # 여기서는 첫 번째 행(첫 번째 분류)만 사용
        
        # 데이터 읽기
        latest_val = parse_numeric(df.iloc[row_idx, latest_col])
        prev_val = parse_numeric(df.iloc[row_idx, prev_year_col])
        
        if debug and matched_region in ['서울', '부산']:
            print(f"DEBUG [{index_name}] {matched_region} 원본: 행{row_idx}, 최신={latest_val}, 전년={prev_val}")
        
        # 변화율 계산
        if latest_val is not None and prev_val is not None:
            if prev_val != 0:
                change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                regional_data[matched_region] = change_rate
                processed_regions.add(matched_region)
                
                if debug and matched_region in ['서울', '부산']:
                    print(f"DEBUG [{index_name}] {matched_region} 계산 완료: {change_rate:.2f}% = ({latest_val} - {prev_val}) / {abs(prev_val)} * 100")
            elif debug:
                print(f"WARNING [{index_name}] {matched_region}: 전년값이 0이어서 계산 불가 (최신={latest_val})")
        elif debug:
            print(f"WARNING [{index_name}] {matched_region}: 값 없음 (최신={latest_val}, 전년={prev_val})")
    
    # 결과 요약
    if debug:
        print(f"\nDEBUG [{index_name}] 추출 결과:")
        print(f"  추출된 지역 수: {len(regional_data)}")
        print(f"  추출된 지역: {sorted(regional_data.keys())}")
        if '서울' in regional_data:
            print(f"  서울: {regional_data['서울']:.2f}%")
        if '부산' in regional_data:
            print(f"  부산: {regional_data['부산']:.2f}%")
        if '전국' in regional_data:
            print(f"  전국: {regional_data['전국']:.2f}%")
        print(f"{'='*60}\n")
    
    return regional_data if len(regional_data) >= 3 else None


