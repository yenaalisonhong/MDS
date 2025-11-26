from fastapi import FastAPI, File, UploadFile, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
import pandas as pd
import numpy as np
from typing import List, Dict, Any, Optional, Tuple
import io
import json
import re
import os
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from pathlib import Path
from regional_data_extractor import (
    extract_regional_data_improved,
    INDICATOR_CONFIG,
    REGION_NAMES
)

app = FastAPI(title="지역경제동향 보도자료 생성 API")

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",  # Vite 기본 포트
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def parse_date_from_label(label: str) -> Optional[datetime]:
    """시간 레이블에서 날짜를 파싱합니다."""
    if not label or pd.isna(label):
        return None
    
    label_str = str(label).strip()
    
    # pandas Timestamp인 경우 직접 변환
    if isinstance(label, pd.Timestamp):
        return label.to_pydatetime()
    
    # 숫자로만 이루어진 경우 (예: 202501, 20250101)
    if label_str.isdigit():
        if len(label_str) == 6:  # YYYYMM
            try:
                return datetime.strptime(label_str, "%Y%m")
            except ValueError:
                pass
        elif len(label_str) == 8:  # YYYYMMDD
            try:
                return datetime.strptime(label_str, "%Y%m%d")
            except ValueError:
                pass
    
    # 다양한 날짜 형식 시도
    date_formats = [
        "%Y-%m-%d",
        "%Y.%m.%d",
        "%Y/%m/%d",
        "%Y년 %m월 %d일",
        "%Y년 %m월",
        "%Y-%m",
        "%Y.%m",
        "%Y/%m",
        "%Y%m%d",
        "%Y%m",
    ]
    
    for fmt in date_formats:
        try:
            return datetime.strptime(label_str, fmt)
        except ValueError:
            continue
    
    return None


def get_quarter(date: datetime) -> int:
    """날짜에서 분기 정보를 반환합니다."""
    return (date.month - 1) // 3 + 1


def get_subject_particle(word: str) -> str:
    """
    보도자료 말투에 맞게 주제격 조사 '은' 또는 '는'을 반환합니다.
    
    Args:
        word: 주제격 조사를 붙일 단어
        
    Returns:
        '은' (받침이 있는 경우) 또는 '는' (받침이 없는 경우)
    """
    if not word:
        return "는"
    
    # 마지막 글자 추출
    last_char = word[-1]
    
    # 한글인지 확인
    if '가' <= last_char <= '힣':
        # 받침 유무 확인: (유니코드 - 0xAC00) % 28
        # 0이면 받침 없음, 0이 아니면 받침 있음
        code = ord(last_char) - 0xAC00
        if code < 0 or code > 11171:  # 한글 범위가 아닌 경우
            return "는"
        
        has_batchim = (code % 28) != 0
        return "은" if has_batchim else "는"
    else:
        # 한글이 아닌 경우 기본값
        return "는"


def format_item_name(item_name: str) -> str:
    """
    항목명에 '지수'를 붙여서 보도자료 형식으로 변환합니다.
    
    Args:
        item_name: 원본 항목명 (예: "식료품 및 비주류음료")
        
    Returns:
        '지수'가 붙은 항목명 (예: "식료품 및 비주류음료 지수")
    """
    if not item_name:
        return item_name
    
    # 이미 "지수"가 포함되어 있으면 그대로 반환
    if "지수" in item_name:
        return item_name
    
    # "총지수"는 그대로 반환
    if "총지수" in item_name:
        return item_name
    
    return f"{item_name} 지수"


def calculate_quarter_over_quarter(
    time_labels: List[str], 
    values: List[float], 
    latest_idx: int
) -> Optional[Tuple[float, float, str]]:
    """
    전기대비(전분기대비)를 계산합니다.
    
    Returns:
        (change_rate, change_amount, prev_quarter_label) 또는 None
    """
    try:
        if latest_idx < 0 or latest_idx >= len(values) or latest_idx >= len(time_labels):
            return None
        
        latest_label = time_labels[latest_idx]
        latest_date = parse_date_from_label(latest_label)
        
        if latest_date is None:
            # 날짜 파싱 실패 시 이전 시점과 비교 (연속된 데이터인 경우)
            if latest_idx > 0:
                latest_val = values[latest_idx]
                prev_val = values[latest_idx - 1]
                if prev_val != 0:
                    change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                    change_amount = latest_val - prev_val
                    return (change_rate, change_amount, time_labels[latest_idx - 1])
            return None
        
        # 이전 분기 날짜 계산
        prev_quarter_date = latest_date - relativedelta(months=3)
        
        # 이전 분기 데이터 찾기
        prev_quarter_idx = None
        for i, label in enumerate(time_labels):
            if i == latest_idx:
                continue
                
            label_date = parse_date_from_label(label)
            if label_date is None:
                continue
            
            # 같은 년도이고 분기가 같은 경우
            if (label_date.year == prev_quarter_date.year and 
                get_quarter(label_date) == get_quarter(prev_quarter_date)):
                prev_quarter_idx = i
                break
        
        if prev_quarter_idx is None:
            # 이전 분기를 찾지 못한 경우, 이전 시점과 비교
            if latest_idx > 0:
                latest_val = values[latest_idx]
                prev_val = values[latest_idx - 1]
                if prev_val != 0:
                    # 이전 값이 매우 작으면 (0.01 미만) 퍼센트 계산 제한
                    if abs(prev_val) < 0.01:
                        change_amount = latest_val - prev_val
                        change_rate = 0.0
                    else:
                        change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                        change_amount = latest_val - prev_val
                        # 비정상적으로 큰 퍼센트 제한 (10000% 이상)
                        if abs(change_rate) > 10000:
                            change_rate = 0.0
                    return (change_rate, change_amount, time_labels[latest_idx - 1])
            return None
        
        if prev_quarter_idx >= len(values):
            return None
        
        latest_val = values[latest_idx]
        prev_quarter_val = values[prev_quarter_idx]
        
        if prev_quarter_val == 0:
            return None
        
        # 이전 값이 매우 작으면 (0.01 미만) 퍼센트 계산 제한
        if abs(prev_quarter_val) < 0.01:
            # 절대 변화량만 반환하고 퍼센트는 0으로 설정
            change_amount = latest_val - prev_quarter_val
            change_rate = 0.0
            return (change_rate, change_amount, time_labels[prev_quarter_idx])
        
        change_amount = latest_val - prev_quarter_val
        change_rate = (change_amount / abs(prev_quarter_val)) * 100
        
        # 비정상적으로 큰 퍼센트 제한 (10000% 이상)
        if abs(change_rate) > 10000:
            change_rate = 0.0
        
        return (change_rate, change_amount, time_labels[prev_quarter_idx])
    except Exception as e:
        print(f"DEBUG: 전기대비(전분기대비) 계산 중 오류 발생: {str(e)}")
        return None


def calculate_year_over_year(
    time_labels: List[str], 
    values: List[float], 
    latest_idx: int
) -> Optional[Tuple[float, float, str]]:
    """
    전년동기대비를 계산합니다.
    
    Returns:
        (change_rate, change_amount, prev_year_label) 또는 None
    """
    try:
        if latest_idx < 0 or latest_idx >= len(values) or latest_idx >= len(time_labels):
            return None
        
        latest_label = time_labels[latest_idx]
        latest_date = parse_date_from_label(latest_label)
        
        if latest_date is None:
            return None
        
        # 전년도 같은 분기/월 날짜 계산
        prev_year_date = latest_date - relativedelta(years=1)
        
        # 전년도 같은 분기/월 데이터 찾기
        prev_year_idx = None
        for i, label in enumerate(time_labels):
            if i == latest_idx:
                continue
                
            label_date = parse_date_from_label(label)
            if label_date is None:
                continue
            
            # 같은 년도이고 같은 분기/월인 경우
            if (label_date.year == prev_year_date.year and 
                label_date.month == prev_year_date.month):
                prev_year_idx = i
                break
        
        if prev_year_idx is None:
            return None
        
        if prev_year_idx >= len(values):
            return None
        
        latest_val = values[latest_idx]
        prev_year_val = values[prev_year_idx]
        
        if prev_year_val == 0:
            return None
        
        change_amount = latest_val - prev_year_val
        change_rate = (change_amount / abs(prev_year_val)) * 100
        
        return (change_rate, change_amount, time_labels[prev_year_idx])
    except Exception as e:
        print(f"DEBUG: 전년동기대비 계산 중 오류 발생: {str(e)}")
        return None


def calculate_month_over_month(
    time_labels: List[str], 
    values: List[float], 
    latest_idx: int
) -> Optional[Tuple[float, float, str]]:
    """
    전월대비를 계산합니다.
    
    Returns:
        (change_rate, change_amount, prev_month_label) 또는 None
    """
    try:
        if latest_idx < 0 or latest_idx >= len(values) or latest_idx >= len(time_labels):
            return None
        
        if latest_idx == 0:
            return None  # 첫 번째 데이터는 이전 데이터가 없음
        
        latest_label = time_labels[latest_idx]
        latest_date = parse_date_from_label(latest_label)
        
        if latest_date is None:
            # 날짜 파싱 실패 시 이전 시점과 비교 (연속된 데이터인 경우)
            latest_val = values[latest_idx]
            prev_val = values[latest_idx - 1]
            if prev_val != 0:
                # 이전 값이 매우 작으면 (0.01 미만) 퍼센트 계산 제한
                if abs(prev_val) < 0.01:
                    change_amount = latest_val - prev_val
                    change_rate = 0.0
                else:
                    change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                    change_amount = latest_val - prev_val
                    # 비정상적으로 큰 퍼센트 제한 (10000% 이상)
                    if abs(change_rate) > 10000:
                        change_rate = 0.0
                return (change_rate, change_amount, time_labels[latest_idx - 1])
            return None
        
        # 한 달 전 날짜 계산
        prev_month_date = latest_date - relativedelta(months=1)
        
        # 한 달 전 데이터 찾기
        prev_month_idx = None
        for i, label in enumerate(time_labels):
            if i == latest_idx:
                continue
                
            label_date = parse_date_from_label(label)
            if label_date is None:
                continue
            
            # 같은 년월인 경우
            if label_date.year == prev_month_date.year and label_date.month == prev_month_date.month:
                prev_month_idx = i
                break
        
        if prev_month_idx is None:
            # 이전 월을 찾지 못한 경우, 이전 시점과 비교
            latest_val = values[latest_idx]
            prev_val = values[latest_idx - 1]
            if prev_val != 0:
                # 이전 값이 매우 작으면 (0.01 미만) 퍼센트 계산 제한
                if abs(prev_val) < 0.01:
                    change_amount = latest_val - prev_val
                    change_rate = 0.0
                else:
                    change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                    change_amount = latest_val - prev_val
                    # 비정상적으로 큰 퍼센트 제한 (10000% 이상)
                    if abs(change_rate) > 10000:
                        change_rate = 0.0
                return (change_rate, change_amount, time_labels[latest_idx - 1])
            return None
        
        if prev_month_idx >= len(values):
            return None
        
        latest_val = values[latest_idx]
        prev_month_val = values[prev_month_idx]
        
        if prev_month_val == 0:
            return None
        
        # 이전 값이 매우 작으면 (0.01 미만) 퍼센트 계산 제한
        if abs(prev_month_val) < 0.01:
            # 절대 변화량만 반환하고 퍼센트는 0으로 설정
            change_amount = latest_val - prev_month_val
            change_rate = 0.0
            return (change_rate, change_amount, time_labels[prev_month_idx])
        
        change_amount = latest_val - prev_month_val
        change_rate = (change_amount / abs(prev_month_val)) * 100
        
        # 비정상적으로 큰 퍼센트 제한 (10000% 이상)
        if abs(change_rate) > 10000:
            change_rate = 0.0
        
        return (change_rate, change_amount, time_labels[prev_month_idx])
    except Exception as e:
        print(f"DEBUG: 전월대비 계산 중 오류 발생: {str(e)}")
        return None


def analyze_excel_data(df: pd.DataFrame) -> Dict[str, Any]:
    """엑셀 데이터를 분석하여 보도자료를 생성합니다."""
    results = []
    
    # 데이터의 기본 정보
    total_rows = len(df)
    total_columns = len(df.columns)
    
    # 디버깅: 모든 열 이름과 샘플 데이터 출력
    print(f"DEBUG: 전체 열 이름 ({len(df.columns)}개): {list(df.columns)}")
    print(f"DEBUG: 데이터프레임 정보:")
    print(f"  - 행 수: {len(df)}")
    print(f"  - 열 수: {len(df.columns)}")
    print(f"  - 열 타입: {[str(df[col].dtype) for col in df.columns[:10]]}")
    print(f"DEBUG: 첫 10행 데이터 (처음 10개 열):")
    for i in range(min(10, len(df))):
        row_data = {}
        for j, col in enumerate(df.columns[:10]):
            val = df.iloc[i, j]
            row_data[col] = val if pd.notna(val) else None
        print(f"  행 {i}: {row_data}")
    
    # 각 열의 샘플 값 출력
    print(f"DEBUG: 각 열의 샘플 값 (처음 5개):")
    for col in df.columns[:10]:
        sample_values = df[col].dropna().head(5).tolist()
        print(f"  {col}: {sample_values}")
    
    # 엑셀 구조 자동 파악: 일반적인 구조 처리
    # 1. 첫 번째 열이 항목명인 경우 찾기
    category_column = None
    region_column = None
    
    # 숫자형이 아닌 열들 찾기 (카테고리 열 후보)
    text_columns = []
    for col in df.columns:
        if not pd.api.types.is_numeric_dtype(df[col]):
            text_columns.append(col)
    
    # 첫 번째 열부터 확인
    if len(df.columns) > 0:
        first_col = df.columns[0]
        # 첫 번째 열이 텍스트이고 여러 고유값을 가지면 카테고리 열로 간주
        if first_col in text_columns:
            unique_count = df[first_col].dropna().nunique()
            if unique_count > 1:
                category_column = first_col
                print(f"DEBUG: 카테고리 열로 인식: {category_column} (고유값 {unique_count}개)")
        
        # 두 번째 열도 확인 (시도별 등)
        if len(df.columns) >= 2:
            second_col = df.columns[1]
            if second_col in text_columns and second_col != category_column:
                if '시도' in str(second_col) or '지역' in str(second_col):
                    region_column = second_col
                    print(f"DEBUG: 지역 열로 인식: {region_column}")
                elif category_column is None:
                    # 첫 번째 열이 카테고리가 아니면 두 번째 열 시도
                    unique_count = df[second_col].dropna().nunique()
                    if unique_count > 1:
                        category_column = second_col
                        print(f"DEBUG: 카테고리 열로 인식: {category_column}")
    
    # 숫자형 열 찾기 (시간별 데이터) - 매우 단순하고 확실한 방식
    numeric_columns = []
    
    # 카테고리/지역 열이 아닌 모든 열을 숫자로 변환 시도
    for col in df.columns:
        if col == category_column or col == region_column:
            continue
        
        # 1단계: 이미 숫자형인지 확인 (가장 확실)
        if pd.api.types.is_numeric_dtype(df[col]):
            valid_count = df[col].notna().sum()
            if valid_count > 0:
                numeric_columns.append(col)
                print(f"DEBUG: 숫자형 열 발견 (dtype): {col} (유효값: {valid_count}개)")
                continue
        
        # 2단계: 전체 열을 숫자로 변환 시도 (가장 확실한 방법)
        try:
            # 문자열 열인 경우 정리
            if df[col].dtype == 'object':
                # 모든 문자열 정리
                cleaned = df[col].astype(str)
                cleaned = cleaned.str.replace(',', '', regex=False)
                cleaned = cleaned.str.replace(' ', '', regex=False)
                cleaned = cleaned.str.replace('(', '', regex=False)
                cleaned = cleaned.str.replace(')', '', regex=False)
                cleaned = cleaned.str.strip()
                # 특수 값 제거
                cleaned = cleaned.replace(['', '-', 'p', 'P', 'O', 'o', 'nan', 'NaN', 'None', 'NULL', 'null'], pd.NA)
            else:
                cleaned = df[col]
            
            # 숫자로 변환 시도
            converted = pd.to_numeric(cleaned, errors='coerce')
            valid_count = converted.notna().sum()
            
            # 유효한 숫자가 1개 이상이면 포함 (매우 관대한 기준)
            if valid_count >= 1:
                numeric_columns.append(col)
                print(f"DEBUG: 숫자형 열 발견 (변환): {col} ({valid_count}개 유효 숫자)")
                # 샘플 출력
                sample = converted.dropna().head(3).tolist()
                print(f"  샘플 값: {sample}")
                continue
        except Exception as e:
            print(f"DEBUG: {col} 변환 시도 중 오류: {str(e)}")
            pass
        
        # 3단계: 날짜 형식 확인
        try:
            date_converted = pd.to_datetime(df[col].dropna(), errors='raise')
            if len(date_converted) > 0:
                numeric_columns.append(col)
                print(f"DEBUG: 날짜 형식 열 발견: {col}")
                continue
        except:
            pass
    
    # 숫자형 열을 찾지 못한 경우 - 최종 시도
    if len(numeric_columns) == 0:
        print("DEBUG: 숫자형 열을 찾지 못했습니다. 최종 시도 - 모든 열 재검사...")
        
        # 카테고리/지역 열이 아닌 모든 열을 포함 (데이터가 있으면)
        for col in df.columns:
            if col == category_column or col == region_column:
                continue
            
            # 데이터가 하나라도 있으면 포함 (매우 관대한 기준)
            if df[col].notna().sum() > 0:
                numeric_columns.append(col)
                print(f"DEBUG: 데이터 있는 열 포함 (최종): {col} (데이터: {df[col].notna().sum()}개)")
        
        if len(numeric_columns) == 0:
            # 정말 모든 열이 비어있는 경우
            error_msg = f"""
엑셀 파일 구조 분석 결과:
- 총 행 수: {len(df)}
- 총 열 수: {len(df.columns)}
- 카테고리 열: {category_column if category_column else '없음'}
- 지역 열: {region_column if region_column else '없음'}
- 숫자형 열: 0개

엑셀 파일이 다음 조건을 만족하는지 확인해주세요:
1. 숫자 데이터가 포함된 열이 있어야 합니다
2. 카테고리 열이 아닌 열에 숫자 값이 있어야 합니다
3. 빈 열이 아닌 데이터가 있는 열이 있어야 합니다
"""
            raise ValueError(error_msg.strip())
    
    print(f"DEBUG: 숫자형 열 {len(numeric_columns)}개 발견: {numeric_columns[:5]}...")
    
    # 모든 항목 수집 (일반적인 구조)
    valid_items = []  # 분석 가능한 모든 항목
    
    if category_column:
        print(f"DEBUG: 카테고리 열: {category_column}, 지역 열: {region_column}")
        
        # 샘플 행에서 숫자 데이터 확인 (디버깅)
        sample_row_idx = df.index[0] if len(df) > 0 else None
        if sample_row_idx is not None:
            print(f"DEBUG: 샘플 행 {sample_row_idx}의 숫자 데이터 확인 중...")
            sample_numeric_count = 0
            for col in numeric_columns[:5]:  # 처음 5개 열만 확인
                val = df.loc[sample_row_idx, col]
                if pd.notna(val):
                    if pd.api.types.is_numeric_dtype(df[col]):
                        if pd.notna(val) and np.isfinite(val):
                            sample_numeric_count += 1
                            print(f"DEBUG: 샘플 - 열 {col}: {val} (숫자형)")
            print(f"DEBUG: 샘플 행에서 발견된 숫자 값: {sample_numeric_count}개")
        
        for row_idx in df.index:
            # 카테고리 값 가져오기 - 실제 항목명 사용
            if pd.isna(df.loc[row_idx, category_column]):
                # 카테고리가 없으면 행 번호 사용하되, 나중에 실제 값으로 대체 시도
                category_value = None
            else:
                category_value = str(df.loc[row_idx, category_column]).strip()
                if not category_value or category_value in ['', 'nan', 'NaN']:
                    category_value = None
                # 숫자만 있어도 그대로 사용 (실제 항목명일 수 있음)
            
            # 카테고리가 없으면 행 번호 사용
            if not category_value:
                category_value = f"항목 {row_idx + 1}"
            
            # 의미없는 값은 스킵하되, 숫자 데이터가 있으면 포함
            skip_row = False
            if category_value in ['합계', '소계']:
                skip_row = True
            
            # 지역 열이 있으면 필터링 (선택적)
            if region_column:
                region_value = str(df.loc[row_idx, region_column]).strip() if pd.notna(df.loc[row_idx, region_column]) else ""
            else:
                region_value = None
            
            # 해당 행에 숫자 데이터가 있는지 확인 (매우 유연한 방식)
            has_numeric_data = False
            numeric_values_count = 0
            numeric_values = []  # 디버깅용
            
            for col in numeric_columns:
                val = df.loc[row_idx, col]
                
                # 이미 NaN이면 스킵
                if pd.isna(val):
                    continue
                
                try:
                    # 숫자형 dtype인 경우 직접 사용 (가장 확실)
                    if pd.api.types.is_numeric_dtype(df[col]):
                        if pd.notna(val) and np.isfinite(val):
                            has_numeric_data = True
                            numeric_values_count += 1
                            numeric_values.append((col, val))
                            if numeric_values_count >= 1:  # 1개만 있어도 충분
                                if numeric_values_count >= 2:  # 2개 이상이면 더 좋음
                                    break
                        continue
                    
                    # 문자열인 경우 처리
                    if isinstance(val, str):
                        val_cleaned = val.strip().replace(',', '').replace(' ', '').replace('(', '').replace(')', '')
                        if val_cleaned == '' or val_cleaned in ['-', 'p', 'P', 'nan', 'NaN', 'None', 'NULL', 'null']:
                            continue
                        
                        # 숫자로 변환 시도
                        try:
                            float_val = pd.to_numeric(val_cleaned, errors='raise')
                        except:
                            float_val = None
                    else:
                        # 이미 숫자형인 경우
                        try:
                            float_val = pd.to_numeric(val, errors='raise')
                        except:
                            float_val = None
                    
                    # 유효한 숫자인지 확인
                    if float_val is not None and pd.notna(float_val) and np.isfinite(float_val):
                        has_numeric_data = True
                        numeric_values_count += 1
                        numeric_values.append((col, float_val))
                        if numeric_values_count >= 1:  # 1개만 있어도 충분
                            if numeric_values_count >= 2:  # 2개 이상이면 더 좋음
                                break
                            
                except Exception as e:
                    # 에러 발생해도 계속 진행
                    pass
            
            # 숫자 데이터가 있으면 항목으로 추가 (합계/소계가 아니면)
            if has_numeric_data and not skip_row:
                valid_items.append({
                    'row_idx': row_idx,
                    'name': category_value,
                    'region': region_value
                })
                if len(valid_items) <= 5:  # 처음 5개만 상세 로그
                    print(f"DEBUG: 분석 항목 추가: {category_value} (행 {row_idx}, 숫자 값 {numeric_values_count}개, 샘플: {numeric_values[:2]})")
        
        print(f"DEBUG: 분석 가능한 항목 수: {len(valid_items)}")
    else:
        # 카테고리 열이 없는 경우 모든 행을 항목으로 처리
        print("DEBUG: 카테고리 열이 없습니다. 모든 행을 검사합니다...")
        for row_idx in df.index:
            has_numeric_data = False
            numeric_values_count = 0
            
            for col in numeric_columns:
                val = df.loc[row_idx, col]
                if pd.notna(val):
                    try:
                        # 문자열인 경우 처리
                        if isinstance(val, str):
                            val_cleaned = val.strip().replace(',', '').replace(' ', '').replace('(', '').replace(')', '')
                            if val_cleaned == '' or val_cleaned == '-' or val_cleaned.lower() in ['p', 'nan', 'none', 'null']:
                                continue
                            try:
                                float_val = float(val_cleaned)
                            except:
                                # pandas의 to_numeric 사용
                                try:
                                    float_val = pd.to_numeric(val_cleaned, errors='raise')
                                except:
                                    continue
                        else:
                            float_val = float(val)
                        
                        # NaN이나 무한대가 아닌 유효한 숫자인지 확인
                        if pd.notna(float_val) and np.isfinite(float_val):
                            has_numeric_data = True
                            numeric_values_count += 1
                            if numeric_values_count >= 1:  # 최소 1개 이상의 숫자 값 필요 (기준 완화)
                                if numeric_values_count >= 2:  # 2개 이상이면 더 좋음
                                    break
                    except Exception as e:
                        # 디버깅: 변환 실패한 값 로그
                        if numeric_values_count == 0:  # 첫 번째 시도만 로그
                            print(f"DEBUG: 행 {row_idx}, 열 {col} 값 변환 실패: {val} (타입: {type(val)})")
                        pass
            
            # 첫 번째 열의 값을 항목명으로 사용 시도
            item_name = f"항목 {row_idx + 1}"
            if len(df.columns) > 0:
                first_col_val = df.loc[row_idx, df.columns[0]]
                if pd.notna(first_col_val):
                    first_col_str = str(first_col_val).strip()
                    if first_col_str and first_col_str not in ['', 'nan', 'NaN', '합계', '소계']:
                        item_name = first_col_str
            
            if has_numeric_data and numeric_values_count >= 1:  # 기준 완화
                valid_items.append({
                    'row_idx': row_idx,
                    'name': item_name,
                    'region': None
                })
                print(f"DEBUG: 분석 항목 추가: {item_name} (행 {row_idx}, 숫자 값 {numeric_values_count}개)")
        
        print(f"DEBUG: 카테고리 열 없음. 모든 행을 항목으로 처리: {len(valid_items)}개")
    
    # 모든 항목 분석
    if len(valid_items) == 0:
        # 더 자세한 에러 정보 제공
        error_details = []
        error_details.append(f"엑셀 파일 구조 분석 결과:")
        error_details.append(f"- 총 행 수: {total_rows}")
        error_details.append(f"- 총 열 수: {total_columns}")
        error_details.append(f"- 카테고리 열: {category_column if category_column else '없음'}")
        error_details.append(f"- 지역 열: {region_column if region_column else '없음'}")
        error_details.append(f"- 숫자형 열: {len(numeric_columns)}개")
        if numeric_columns:
            error_details.append(f"- 숫자형 열 목록: {numeric_columns[:5]}")
        error_details.append("\n엑셀 파일이 다음 조건을 만족하는지 확인해주세요:")
        error_details.append("1. 최소 2개 이상의 숫자 데이터 열이 있어야 합니다")
        error_details.append("2. 각 행에 최소 2개 이상의 숫자 값이 있어야 합니다")
        error_details.append("3. 첫 번째 열에 항목명이 있거나, 각 행에 숫자 데이터가 있어야 합니다")
        
        raise ValueError("\n".join(error_details))
    
    if len(numeric_columns) < 2:
        raise ValueError("시간별 데이터가 부족합니다. 최소 2개 이상의 시점이 필요합니다.")
    
    # 각 항목별로 시간에 따른 변화량 계산
    item_changes = []
    
    for item_info in valid_items:
        row_idx = item_info['row_idx']
        item_name_raw = item_info['name']
        
        # 항목명 정리
        item_name = format_item_name(item_name_raw) if '지수' not in item_name_raw else item_name_raw
        
        # 해당 항목의 모든 시점 데이터 수집
        item_values = []
        time_labels = []
        
        for time_col in numeric_columns:
            try:
                val = df.loc[row_idx, time_col]
                if pd.notna(val):
                    item_values.append(float(val))
                    # 시간 라벨 처리
                    if isinstance(time_col, pd.Timestamp):
                        time_labels.append(time_col.strftime("%Y-%m"))
                    elif isinstance(time_col, (int, float)) and time_col > 190000:  # YYYYMM 형식
                        time_labels.append(str(int(time_col)))
                    else:
                        time_labels.append(str(time_col))
            except:
                continue
        
        if len(item_values) < 2:
            continue  # 최소 2개 시점 필요
        
        # 변화량 계산
        latest_val = item_values[-1]
        prev_val = item_values[-2]
        
        # 전기대비(전분기대비) 계산
        qoq_result = calculate_quarter_over_quarter(
            time_labels, 
            item_values, 
            len(item_values) - 1
        )
        
        if qoq_result:
            change_rate, change_amount, prev_quarter_label = qoq_result
        else:
            # 이전 시점과 비교
            if prev_val != 0:
                change_amount = latest_val - prev_val
                change_rate = (change_amount / abs(prev_val)) * 100
            else:
                change_rate = 0
                change_amount = 0
        
        # 전체 기간 변화량 (첫 시점 대비)
        first_val = item_values[0]
        total_change = latest_val - first_val
        total_change_rate = (total_change / abs(first_val)) * 100 if first_val != 0 else 0
        
        item_changes.append({
            'name': item_name,
            'name_raw': item_name_raw,  # 원본 항목명 저장
            'row_idx': row_idx,  # 행 인덱스 저장
            'change_amount': change_amount,
            'change_rate': change_rate,
            'latest_val': latest_val,
            'prev_val': prev_val,
            'values': item_values,
            'time_labels': time_labels,
            'total_change_rate': total_change_rate,
            'abs_change_rate': abs(change_rate)
        })
    
    # 변화폭이 큰 상위 5개 항목 추출
    if len(item_changes) > 0:
        # 절댓값 기준으로 변화율이 큰 순서로 정렬
        item_changes_sorted = sorted(item_changes, key=lambda x: x['abs_change_rate'], reverse=True)
        
        # 상위 5개만 선택
        top_items = item_changes_sorted[:5]
        
        print(f"DEBUG: 상위 {len(top_items)}개 항목 선택")
        
        # 선택된 항목들을 결과에 추가
        for item_data in top_items:
            item_name_raw = item_data.get('name_raw', item_data['name'])
            row_idx = item_data.get('row_idx', None)
            
            # "항목 XX" 형식인 경우 실제 카테고리 값 찾기
            if (item_name_raw.startswith("항목 ") or item_name_raw.isdigit()) and category_column and row_idx is not None:
                try:
                    actual_category = str(df.loc[row_idx, category_column]).strip()
                    if actual_category and actual_category not in ['', 'nan', 'NaN', '합계', '소계']:
                        item_name_raw = actual_category
                except Exception as e:
                    print(f"DEBUG: 실제 카테고리 값 찾기 실패: {str(e)}")
            
            # 항목명 정리 (지수 추가)
            if '지수' not in item_name_raw:
                item_name = format_item_name(item_name_raw)
            else:
                item_name = item_name_raw
            
            change_amount = item_data['change_amount']
            change_rate = item_data['change_rate']
            latest_val = item_data['latest_val']
            prev_val = item_data['prev_val']
            item_values = item_data['values']
            time_labels = item_data['time_labels']
            total_change_rate = item_data['total_change_rate']
            
            # 보도자료 스타일 description
            if change_rate > 0:
                trend_word = "상승"
                trend_symbol = "상승"
                change_word = "상승폭"
            else:
                trend_word = "하락"
                trend_symbol = "하락"
                change_word = "하락폭"
            
            # 전월대비 계산 시도 (월별 데이터인 경우)
            mom_result = calculate_month_over_month(
                time_labels, 
                item_values, 
                len(item_values) - 1
            )
            
            # 전기대비(전분기대비) 계산 시도
            qoq_result = calculate_quarter_over_quarter(
                time_labels, 
                item_values, 
                len(item_values) - 1
            )
            
            particle = get_subject_particle(item_name)
            
            # 퍼센트가 비정상적으로 크면 (1000% 이상) 제한
            def format_percentage(rate):
                if abs(rate) > 1000:
                    return f"{abs(rate):,.0f}"
                elif abs(rate) > 100:
                    return f"{abs(rate):.1f}"
                else:
                    return f"{abs(rate):.1f}"
            
            # 전월대비가 있으면 우선 사용 (월별 데이터인 경우)
            if mom_result:
                mom_rate, mom_amount, prev_month_label = mom_result
                # 비정상적으로 큰 퍼센트는 제한
                if abs(mom_rate) > 10000:
                    mom_rate = 0  # 계산 오류로 간주
                    mom_amount = latest_val - prev_val if prev_val != 0 else 0
                    if prev_val != 0:
                        mom_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                
                # 날짜 포맷팅
                latest_date_str = time_labels[-1]
                prev_date_str = prev_month_label
                
                description = f"{item_name}{particle} {latest_date_str}에 {latest_val:.2f}를 기록, "
                description += f"전기({prev_date_str}) 대비 {format_percentage(mom_rate)}% {trend_word}. "
                description += f"{change_word}은 {abs(mom_amount):.2f}이며, "
                description += f"전체 기간 동안 {format_percentage(total_change_rate)}% {trend_word}세."
                change_rate = mom_rate
                change_amount = mom_amount
            elif qoq_result:
                qoq_rate, qoq_amount, prev_quarter_label = qoq_result
                # 비정상적으로 큰 퍼센트는 제한
                if abs(qoq_rate) > 10000:
                    qoq_rate = 0  # 계산 오류로 간주
                    qoq_amount = latest_val - prev_val if prev_val != 0 else 0
                    if prev_val != 0:
                        qoq_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                
                description = f"{item_name}{particle} {time_labels[-1]}에 {latest_val:.2f}를 기록, "
                description += f"전기({prev_quarter_label}) 대비 {format_percentage(qoq_rate)}% {trend_word}. "
                description += f"{change_word}은 {abs(qoq_amount):.2f}이며, "
                description += f"전체 기간 동안 {format_percentage(total_change_rate)}% {trend_word}세."
                change_rate = qoq_rate
                change_amount = qoq_amount
            else:
                # 비정상적으로 큰 퍼센트는 제한
                if abs(change_rate) > 10000:
                    change_rate = 0  # 계산 오류로 간주
                    change_amount = latest_val - prev_val if prev_val != 0 else 0
                    if prev_val != 0:
                        change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                
                description = f"{item_name}{particle} {time_labels[-1]}에 {latest_val:.2f}를 기록, "
                description += f"전기({time_labels[-2]}) 대비 {format_percentage(change_rate)}% {trend_word}. "
                description += f"{change_word}은 {abs(change_amount):.2f}이며, "
                description += f"전체 기간 동안 {format_percentage(total_change_rate)}% {trend_word}세."
            
            # 인사이트 생성 (간결하게)
            insights = []
            particle = get_subject_particle(item_name)
            
            # 전기대비 인사이트 (비정상적으로 큰 퍼센트는 제한)
            formatted_rate = format_percentage(change_rate) if abs(change_rate) <= 10000 else "0.0"
            insights.append(
                f"【전기대비】 {item_name}{particle} {formatted_rate}% {trend_word}, "
                f"{abs(change_amount):.2f}의 {trend_symbol}폭 기록."
            )
            
            # 전년동기대비 계산 및 인사이트 추가
            yoy_result = calculate_year_over_year(
                time_labels, 
                item_values, 
                len(item_values) - 1
            )
            if yoy_result:
                yoy_rate, yoy_amount, prev_year_label = yoy_result
                if yoy_rate > 0:
                    yoy_trend = "상승"
                else:
                    yoy_trend = "하락"
                
                insights.append(
                    f"【전년동기대비】 {item_name}{particle} {abs(yoy_rate):.1f}% {yoy_trend}, "
                    f"{abs(yoy_amount):,.2f}의 변화폭 기록."
                )
            
            # 특이사항 추가 (큰 변화폭인 경우, 비정상적으로 큰 값은 제외)
            if 10 < abs(change_rate) <= 10000:
                formatted_rate = format_percentage(change_rate)
                insights.append(
                    f"※ {item_name}{particle} {formatted_rate}%의 큰 {trend_symbol}폭으로 주목할 만한 변화."
                )
            
            # 차트 데이터 생성 (시간별 추이)
            chart_type = "line" if len(item_values) > 5 else "bar"
            chart_data = {
                "labels": time_labels,
                "datasets": [{
                    "label": item_name,
                    "data": item_values,
                    "backgroundColor": "rgba(102, 126, 234, 0.6)",
                    "borderColor": "rgba(102, 126, 234, 1)"
                }]
            }
            
            # 지역별 요약 정보 생성
            regional_summary = ""
            regional_table = ""
            try:
                # 실제 항목명 사용
                # "항목 XX" 형식인 경우 실제 카테고리 값 찾기
                index_name_clean = item_name_raw
                if (item_name_raw.startswith("항목 ") or item_name_raw.isdigit()) and category_column and row_idx is not None:
                    try:
                        actual_category = str(df.loc[row_idx, category_column]).strip()
                        if actual_category and actual_category not in ['', 'nan', 'NaN', '합계', '소계']:
                            index_name_clean = actual_category
                    except:
                        pass
                
                # 지수명에서 "지수" 제거
                index_name_clean = index_name_clean.replace(" 지수", "").replace("지수", "").strip()
                
                if index_name_clean and index_name_clean not in ['합계', '소계'] and not index_name_clean.startswith("항목 "):
                    regional_analysis = analyze_regional_data_by_index(
                        df, 
                        index_name_clean,
                        category_column,
                        region_column,
                        numeric_columns
                    )
                    
                    if regional_analysis and regional_analysis.get('regions'):
                        # 지역 데이터가 너무 많으면 (예: 100개 이상) 무시 (잘못된 매칭)
                        regions_count = len(regional_analysis.get('regions', []))
                        if regions_count > 50:  # 비정상적으로 많은 지역은 무시
                            print(f"DEBUG: 지역 데이터가 너무 많음 ({regions_count}개), 무시")
                        else:
                            try:
                                # index_name을 실제 항목명으로 업데이트 (지수 추가)
                                index_name_for_summary = format_item_name(index_name_clean)
                                regional_analysis['index_name'] = index_name_for_summary
                                summary = format_regional_summary(regional_analysis)
                                if summary and summary.strip():
                                    regional_summary = summary
                            except Exception as e:
                                print(f"DEBUG: 지역별 요약 포맷팅 오류 (무시): {str(e)}")
                            
                            try:
                                table = generate_regional_table(regional_analysis)
                                if table and table.strip():
                                    regional_table = table
                            except Exception as e:
                                print(f"DEBUG: 지역별 표 생성 오류 (무시): {str(e)}")
            except Exception as e:
                import traceback
                print(f"DEBUG: 지역별 분석 중 오류 (무시): {str(e)}")
                print(f"DEBUG: 트레이스백: {traceback.format_exc()}")
            
            # 결과 딕셔너리 생성 (안전하게)
            try:
                result_dict = {
                    "id": len(results) + 1,
                    "title": f"{item_name} 변화량 분석",
                    "description": description,
                    "chartType": chart_type,
                    "chartData": chart_data,
                    "insights": insights[:3] if insights else []
                }
                # regionalSummary와 regionalTable은 빈 문자열이 아닐 때만 추가
                if regional_summary and regional_summary.strip():
                    result_dict["regionalSummary"] = regional_summary
                if regional_table and regional_table.strip():
                    result_dict["regionalTable"] = regional_table
                
                results.append(result_dict)
            except Exception as e:
                print(f"DEBUG: 결과 딕셔너리 생성 오류: {str(e)}")
                # 기본 결과만 추가
                results.append({
                    "id": len(results) + 1,
                    "title": f"{item_name} 변화량 분석",
                    "description": description,
                    "chartType": chart_type,
                    "chartData": chart_data,
                    "insights": insights[:3] if insights else []
                })
    
    
    return {
        "analysisResults": results,
        "totalRows": total_rows,
        "totalColumns": total_columns
    }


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


def load_template(template_path: str = "press_release_template.md") -> Tuple[str, Dict[str, str]]:
    """
    템플릿 파일을 로드하고 변수 정보를 파싱합니다.
    
    Returns:
        (template_text, variable_map): 템플릿 텍스트와 변수명->원본값 매핑
    """
    # 템플릿 파일 경로 찾기
    template_file = Path(__file__).parent / template_path  # backend 디렉토리에서 먼저 찾기
    if not template_file.exists():
        # 상위 디렉토리에서 찾기
        template_file = Path(__file__).parent.parent / template_path
        if not template_file.exists():
            raise FileNotFoundError(f"템플릿 파일을 찾을 수 없습니다: {template_path}")
    
    with open(template_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 변수 정보 파싱 (주석 부분)
    variable_map = {}
    comment_match = re.search(r'<!-- 변수 정보:\n(.*?)-->', content, re.DOTALL)
    
    if comment_match:
        var_info_text = comment_match.group(1)
        for line in var_info_text.strip().split('\n'):
            if ':' in line:
                parts = line.strip().split(':', 1)
                if len(parts) == 2:
                    var_name = parts[0].strip()
                    var_value = parts[1].strip()
                    variable_map[var_name] = var_value
    
    # 주석 부분 제거
    template_text = re.sub(r'<!-- 변수 정보:.*?-->', '', content, flags=re.DOTALL).strip()
    
    return template_text, variable_map


def map_excel_to_template(df: pd.DataFrame, template_text: str, variable_map: Dict[str, str]) -> str:
    """
    엑셀 데이터를 템플릿 변수에 매핑하여 최종 보도자료를 생성합니다.
    
    Args:
        df: 엑셀 데이터프레임
        template_text: 템플릿 텍스트
        variable_map: 변수명->원본값 매핑 (참고용)
        
    Returns:
        변수가 채워진 최종 보도자료
    """
    # 엑셀에서 숫자 데이터 추출 (순서대로)
    numeric_data = []
    for col in df.columns:
        col_data = df[col].dropna()
        for val in col_data:
            if pd.api.types.is_numeric_dtype(type(val)) or isinstance(val, (int, float)):
                numeric_data.append(val)
    
    # 템플릿에서 모든 변수 찾기
    variable_pattern = r'\{\{value_(\d+)\}\}'
    matches = list(re.finditer(variable_pattern, template_text))
    
    # 변수 번호별로 엑셀 데이터 매핑
    result_text = template_text
    value_mapping = {}
    
    # 변수 번호 추출 및 정렬
    var_numbers = sorted(set(int(m.group(1)) for m in matches))
    
    # 엑셀 데이터를 변수에 매핑
    for idx, var_num in enumerate(var_numbers):
        var_name = f"value_{var_num}"
        if idx < len(numeric_data):
            # 숫자 포맷팅 (원본 형식 유지 시도)
            original_value = variable_map.get(var_name, "")
            new_value = numeric_data[idx]
            
            # 원본이 퍼센트인 경우
            if '%' in str(original_value):
                value_mapping[var_name] = f"{new_value}%"
            # 원본이 소수점이 있는 경우
            elif '.' in str(original_value):
                value_mapping[var_name] = f"{new_value:.1f}" if isinstance(new_value, float) else str(new_value)
            else:
                value_mapping[var_name] = str(int(new_value)) if isinstance(new_value, float) and new_value.is_integer() else str(new_value)
        else:
            # 엑셀 데이터가 부족한 경우 원본 값 유지
            value_mapping[var_name] = variable_map.get(var_name, "")
    
    # trend_up, trend_down 처리
    trend_mapping = {
        '{{trend_up}}': '증가',
        '{{trend_down}}': '감소'
    }
    
    # 변수 치환
    for var_name, var_value in value_mapping.items():
        pattern = r'\{\{' + re.escape(var_name) + r'\}\}'
        result_text = re.sub(pattern, var_value, result_text)
    
    # trend 변수 치환
    for trend_var, trend_value in trend_mapping.items():
        result_text = result_text.replace(trend_var, trend_value)
    
    return result_text


def analyze_regional_data_by_index(
    df: pd.DataFrame, 
    index_name: str,
    category_column: Optional[str] = None,
    region_column: Optional[str] = None,
    time_columns: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    특정 지수에 대한 지역별 데이터를 분석합니다.
    
    Args:
        df: 엑셀 데이터프레임
        index_name: 지수명 (예: "광공업생산", "서비스업생산")
        category_column: 항목명 열
        region_column: 지역명 열
        time_columns: 시간별 데이터 열 목록
        
    Returns:
        {
            'index_name': 지수명,
            'regions': [
                {'name': 지역명, 'change_rate': 변화율, 'latest_value': 최신값},
                ...
            ],
            'national_average': 전국 평균 변화율,
            'increasing_regions': 증가한 지역들 (증가율 높은 순),
            'decreasing_regions': 감소한 지역들 (감소율 높은 순)
        }
    """
    # 지역별 데이터 수집
    regional_data = []
    
    # 카테고리 열과 지역 열 자동 감지
    if category_column is None or region_column is None:
        text_columns = []
        for col in df.columns:
            if not pd.api.types.is_numeric_dtype(df[col]):
                text_columns.append(col)
        
        # 첫 번째 열이 카테고리 열
        if len(df.columns) > 0 and df.columns[0] in text_columns:
            category_column = df.columns[0]
        
        # 두 번째 열이 지역 열
        if len(df.columns) > 1 and df.columns[1] in text_columns:
            region_column = df.columns[1]
    
    # 시간별 데이터 열 찾기
    if time_columns is None:
        time_columns = []
        for col in df.columns:
            if col != category_column and col != region_column:
                if pd.api.types.is_numeric_dtype(df[col]) or df[col].dtype == 'object':
                    # 숫자로 변환 가능한지 확인
                    try:
                        sample = df[col].dropna().head(5)
                        if len(sample) > 0:
                            # 숫자형이거나 숫자로 변환 가능한 경우
                            if pd.api.types.is_numeric_dtype(df[col]):
                                time_columns.append(col)
                            else:
                                # 문자열인 경우 숫자로 변환 시도
                                cleaned = sample.astype(str).str.replace(',', '').str.replace(' ', '')
                                pd.to_numeric(cleaned, errors='raise')
                                time_columns.append(col)
                    except:
                        pass
    
    if not time_columns:
        return {
            'index_name': index_name,
            'regions': [],
            'national_average': 0.0,
            'increasing_regions': [],
            'decreasing_regions': []
        }
    
    # 최신 시점과 전년동분기 시점 찾기
    latest_col = time_columns[-1] if time_columns else None
    prev_year_col = None
    
    if latest_col:
        # 전년동분기 시점 찾기 (간단히 이전 시점 사용)
        if len(time_columns) >= 2:
            # 분기 데이터인 경우 4개 시점 전
            if len(time_columns) >= 4:
                prev_year_col = time_columns[-4]
            else:
                prev_year_col = time_columns[0]
    
    # 해당 지수 데이터 찾기
    if category_column and region_column and latest_col and prev_year_col:
        # 이미 처리한 지역 추적 (중복 방지)
        processed_regions = {}
        
        # 카테고리 값이 index_name과 일치하는 모든 행 찾기
        for idx in df.index:
            category_val = str(df.loc[idx, category_column]).strip() if pd.notna(df.loc[idx, category_column]) else ""
            region_name = str(df.loc[idx, region_column]).strip() if pd.notna(df.loc[idx, region_column]) else ""
            
            # 유효하지 않은 값 스킵
            if not category_val or not region_name:
                continue
            if region_name in ['합계', '소계', '전국']:
                continue
            if category_val in ['합계', '소계', '전국']:
                continue
            
            # 지수명 매칭 확인 - 더 엄격한 매칭
            category_matched = False
            # "지수" 제거 후 비교
            category_val_clean = category_val.replace(" 지수", "").replace("지수", "").strip()
            index_name_clean = index_name.replace(" 지수", "").replace("지수", "").strip()
            
            if index_name_clean == category_val_clean:
                category_matched = True
            elif index_name_clean in category_val_clean and len(index_name_clean) >= 3:  # 최소 3글자 이상
                category_matched = True
            elif category_val_clean in index_name_clean and len(category_val_clean) >= 3:
                category_matched = True
            
            if not category_matched:
                continue
            
            # 최신값과 전년값 추출
            latest_val = None
            prev_val = None
            
            try:
                val = df.loc[idx, latest_col]
                if pd.notna(val):
                    if isinstance(val, str):
                        val = val.replace(',', '').replace(' ', '').strip()
                        if val in ['-', '', 'nan', 'NaN', 'p', 'P']:
                            val = None
                    if val is not None:
                        latest_val = float(val)
            except:
                pass
            
            try:
                val = df.loc[idx, prev_year_col]
                if pd.notna(val):
                    if isinstance(val, str):
                        val = val.replace(',', '').replace(' ', '').strip()
                        if val in ['-', '', 'nan', 'NaN', 'p', 'P']:
                            val = None
                    if val is not None:
                        prev_val = float(val)
            except:
                pass
            
            # 유효한 데이터만 저장 (중복 지역은 첫 번째 값만 사용)
            if latest_val is not None and prev_val is not None and prev_val != 0:
                change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                
                # 비정상적인 값 필터링
                # 1. 변화율이 1000% 이상인 경우 제외
                # 2. 변화율이 -100%인 경우 제외
                # 3. 최신값과 전년값이 비정상적으로 크거나 작은 경우 제외
                if abs(change_rate) <= 1000 and change_rate != -100.0:
                    # 값이 비정상적으로 큰 경우 제외 (예: 10억 이상)
                    if abs(latest_val) < 1e10 and abs(prev_val) < 1e10:
                        # 중복 지역 처리: 같은 지역이 이미 있으면 무시 (첫 번째 값만 사용)
                        if region_name not in processed_regions:
                            regional_data.append({
                                'name': region_name,
                                'change_rate': change_rate,
                                'latest_value': latest_val
                            })
                            processed_regions[region_name] = True
    
    # 증가/감소 지역 분류
    # 증가 지역: 증가율이 높은 순서대로 정렬
    increasing_regions = sorted(
        [r for r in regional_data if r['change_rate'] > 0],
        key=lambda x: x['change_rate'],
        reverse=True
    )
    # 감소 지역: 감소율의 절댓값이 큰 순서대로 정렬 (예: -8.6%가 -5.4%보다 먼저)
    decreasing_regions = sorted(
        [r for r in regional_data if r['change_rate'] < 0],
        key=lambda x: abs(x['change_rate']),
        reverse=True
    )
    
    # 전국 평균 계산
    if regional_data:
        national_average = sum(r['change_rate'] for r in regional_data) / len(regional_data)
    else:
        national_average = 0.0
    
    # 지역 데이터가 없는 경우 빈 결과 반환
    if not regional_data:
        return {
            'index_name': index_name,
            'regions': [],
            'national_average': 0.0,
            'increasing_regions': [],
            'decreasing_regions': []
        }
    
    return {
        'index_name': index_name,
        'regions': regional_data,
        'national_average': national_average,
        'increasing_regions': increasing_regions,
        'decreasing_regions': decreasing_regions
    }


def format_regional_summary(regional_analysis: Dict[str, Any]) -> str:
    """
    지역별 분석 결과를 특정 형식으로 포맷팅합니다.
    
    예시:
    □ 광공업생산은 충북(19.1%), 경기(15.9%) 등 10개 시도에서 전년동분기대비 증가, 
    서울(-8.6%), 전남(-5.4%) 등 7개 시도는 감소[전국: 5.8%]
    """
    try:
        index_name = regional_analysis.get('index_name', '')
        if not index_name:
            return ""
        
        increasing = regional_analysis.get('increasing_regions', [])
        decreasing = regional_analysis.get('decreasing_regions', [])
        national_avg = regional_analysis.get('national_average', 0.0)
        
        # national_avg가 숫자가 아닌 경우 처리
        try:
            national_avg = float(national_avg)
        except (ValueError, TypeError):
            national_avg = 0.0
        
        # 주제격 조사
        particle = get_subject_particle(index_name)
        
        # 증가 지역 포맷팅
        increasing_text = ""
        if increasing:
            # 상위 2개 지역만 표시
            top_increasing = increasing[:2]
            # 양수는 그대로 표시
            increasing_parts = []
            for r in top_increasing:
                try:
                    name = str(r.get('name', ''))
                    change_rate = float(r.get('change_rate', 0.0))
                    increasing_parts.append(f"{name}({change_rate:.1f}%)")
                except (ValueError, TypeError, KeyError):
                    continue
            if increasing_parts:
                increasing_text = ", ".join(increasing_parts)
                increasing_text += f" 등 {len(increasing)}개 시도에서 전년동분기대비 증가"
            else:
                increasing_text = f"{len(increasing)}개 시도에서 전년동분기대비 증가"
        else:
            increasing_text = "0개 시도에서 전년동분기대비 증가"
        
        # 감소 지역 포맷팅
        decreasing_text = ""
        if decreasing:
            # 상위 2개 지역만 표시 (절댓값이 큰 순서 = 감소율이 큰 순서)
            top_decreasing = decreasing[:2]
            # 음수는 괄호 안에 절댓값으로 표시 (예: -8.6% -> (-8.6%))
            decreasing_parts = []
            for r in top_decreasing:
                try:
                    name = str(r.get('name', ''))
                    change_rate = float(r.get('change_rate', 0.0))
                    decreasing_parts.append(f"{name}({change_rate:.1f}%)")
                except (ValueError, TypeError, KeyError):
                    continue
            if decreasing_parts:
                decreasing_text = ", ".join(decreasing_parts)
                decreasing_text += f" 등 {len(decreasing)}개 시도는 감소"
            else:
                decreasing_text = f"{len(decreasing)}개 시도는 감소"
        else:
            decreasing_text = "0개 시도는 감소"
        
        # 최종 포맷팅
        # index_name은 실제 카테고리 값이므로 그대로 사용
        # 숫자만 있는 경우도 그대로 사용 (예: "24" -> "24는")
        display_name = index_name
        
        result = f"□ {display_name}{particle} {increasing_text}, {decreasing_text}[전국: {national_avg:.1f}%]"
        
        return result
    except Exception as e:
        print(f"DEBUG: format_regional_summary 오류: {str(e)}")
        return ""


def generate_regional_table(regional_analysis: Dict[str, Any]) -> str:
    """
    지역별 데이터를 표 형식으로 생성합니다.
    """
    regions = regional_analysis['regions']
    index_name = regional_analysis['index_name']
    
    if not regions:
        return ""
    
    # 표 헤더
    table = f"| 지역 | 변화율(%) | 최신값 |\n"
    table += f"|------|----------|--------|\n"
    
    # 증가 지역 먼저 (증가율 높은 순)
    increasing = sorted(
        [r for r in regions if r['change_rate'] > 0],
        key=lambda x: x['change_rate'],
        reverse=True
    )
    for region in increasing:
        table += f"| {region['name']} | {region['change_rate']:.1f} | {region['latest_value']:.2f} |\n"
    
    # 감소 지역 (감소율의 절댓값이 큰 순 = 감소율이 큰 순)
    decreasing = sorted(
        [r for r in regions if r['change_rate'] < 0],
        key=lambda x: abs(x['change_rate']),
        reverse=True
    )
    for region in decreasing:
        table += f"| {region['name']} | {region['change_rate']:.1f} | {region['latest_value']:.2f} |\n"
    
    # 변화 없는 지역
    unchanged = [r for r in regions if r['change_rate'] == 0]
    for region in unchanged:
        table += f"| {region['name']} | 0.0 | {region['latest_value']:.2f} |\n"
    
    return table


def generate_analysis_summary(analysis_results: List[Dict], df: Optional[pd.DataFrame] = None) -> str:
    """엑셀 데이터를 읽어서 요약과 종합 표를 생성합니다 (중간 산출물)."""
    try:
        if df is None or df.empty:
            print("DEBUG: generate_analysis_summary - df가 None이거나 비어있음")
            return "# 분석 결과\n\n엑셀 데이터가 없습니다.\n"
        
        print(f"DEBUG: generate_analysis_summary 시작 - df shape: {df.shape}, columns: {list(df.columns)}")
        
        now = datetime.now()
        year = now.year
        month = now.month
        quarter = (month - 1) // 3 + 1
        
        # 제공된 형식대로 (150-184줄) - 헤더 없이 바로 시작
        markdown = f"\n{year}년 {quarter}/{4 if quarter == 4 else quarter}분기 지역경제동향\n"
        markdown += "Ⅰ 요약\n"
        
        # 엑셀 데이터에서 카테고리, 지역, 시간 열 찾기
        category_column = None
        region_column = None
        time_columns = []
        
        # 카테고리 열 찾기
        for col in df.columns:
            col_str = str(col).strip().lower()
            if any(keyword in col_str for keyword in ['항목', '카테고리', 'category', '지수', 'index', '구분']):
                category_column = col
                print(f"DEBUG: 카테고리 열 찾음: {col}")
                break
        
        # 지역 열 찾기
        for col in df.columns:
            col_str = str(col).strip().lower()
            if any(keyword in col_str for keyword in ['지역', '시도', 'region', '시·도', '시도명']):
                region_column = col
                print(f"DEBUG: 지역 열 찾음: {col}")
                break
        
        # 시간 열 찾기 (숫자형 또는 날짜 형식)
        for col in df.columns:
            if col == category_column or col == region_column:
                continue
            if pd.api.types.is_numeric_dtype(df[col]) or '년' in str(col) or '분기' in str(col) or '월' in str(col):
                time_columns.append(col)
        
        if not time_columns:
            for col in df.columns:
                if col != category_column and col != region_column:
                    if pd.api.types.is_numeric_dtype(df[col]):
                        time_columns.append(col)
        
        print(f"DEBUG: 시간 열 수: {len(time_columns)}, 시간 열 목록: {time_columns[:5]}")
        
        if not category_column or not region_column or not time_columns:
            error_msg = f"# 분석 결과\n\n엑셀 파일 구조를 분석할 수 없습니다.\n\n- 카테고리 열: {category_column}\n- 지역 열: {region_column}\n- 시간 열: {len(time_columns)}개"
            print(f"DEBUG: {error_msg}")
            return error_msg
        
        # 모든 고유한 카테고리 값 찾기
        unique_categories = df[category_column].dropna().unique()
        unique_categories = [str(c).strip() for c in unique_categories if str(c).strip() and str(c).strip() not in ['합계', '소계', '전국', 'nan', 'NaN']]
        
        print(f"DEBUG: 고유 카테고리 수: {len(unique_categories)}, 샘플: {unique_categories[:5]}")
        
        # 시간 열에서 최신 열과 전년 동분기 열 찾기
        if len(time_columns) < 2:
            error_msg = f"# 분석 결과\n\n시간 데이터가 충분하지 않습니다. (필요: 2개 이상, 실제: {len(time_columns)}개)"
            print(f"DEBUG: {error_msg}")
            return error_msg
        
        latest_col = time_columns[-1]  # 마지막 열이 최신
        # 전년 동분기 열 찾기 (4개 분기 전)
        prev_year_col = None
        if len(time_columns) >= 4:
            prev_year_col = time_columns[-4]
        elif len(time_columns) >= 2:
            prev_year_col = time_columns[0]
        
        print(f"DEBUG: 최신 열: {latest_col}, 전년 동분기 열: {prev_year_col}")
        
        if prev_year_col is None:
            error_msg = "# 분석 결과\n\n전년 동분기 데이터를 찾을 수 없습니다.\n"
            print(f"DEBUG: {error_msg}")
            return error_msg
        
        # 각 카테고리에 대해 지역별 분석 수행
        all_index_data = {}  # {지수명: {지역명: 변화율}}
        regional_summaries = []
        
        print(f"DEBUG: 카테고리 분석 시작 - 총 {len(unique_categories[:10])}개 처리")
        
        for category in unique_categories[:10]:  # 최대 10개만 처리
            try:
                category_str = str(category).strip()
                if not category_str or category_str in ['합계', '소계', '전국']:
                    continue
                
                print(f"DEBUG: 카테고리 '{category_str}' 분석 중...")
                
                # 지역별 분석 수행
                regional_analysis = analyze_regional_data_by_index(
                    df, 
                    category_str,
                    category_column,
                    region_column,
                    time_columns
                )
                
                if not regional_analysis or not regional_analysis.get('regions'):
                    print(f"DEBUG: 카테고리 '{category_str}' - 지역 데이터 없음")
                    continue
                
                print(f"DEBUG: 카테고리 '{category_str}' - {len(regional_analysis.get('regions', []))}개 지역 데이터 찾음")
                
                # 지수명 정리 - 실제 카테고리 값을 그대로 사용
                # 숫자만 있는 경우는 "항목 XX"로 표시하지 않고 실제 카테고리 값 사용
                index_name = category_str  # 실제 카테고리 값 그대로 사용
                
                # 요약 생성
                regional_analysis['index_name'] = index_name
                summary = format_regional_summary(regional_analysis)
                if summary and summary.strip():
                    regional_summaries.append({
                        'index_name': index_name,
                        'summary': summary,
                        'regional_analysis': regional_analysis
                    })
                    
                    # 지역별 데이터 저장
                    for region_data in regional_analysis['regions']:
                        region_name = region_data['name']
                        change_rate = region_data['change_rate']
                        if index_name not in all_index_data:
                            all_index_data[index_name] = {}
                        all_index_data[index_name][region_name] = change_rate
                else:
                    print(f"DEBUG: 카테고리 '{category_str}' - 요약 생성 실패")
                        
            except Exception as e:
                import traceback
                print(f"DEBUG: 카테고리 {category} 분석 중 오류: {str(e)}")
                print(f"DEBUG: 트레이스백: {traceback.format_exc()}")
                continue
        
        print(f"DEBUG: 총 {len(regional_summaries)}개 요약 생성 완료")
        
        # 요약 출력 (첫 번째는 •, 나머지는 ◦)
        for idx, item in enumerate(regional_summaries):
            summary = item['summary']
            if idx == 0:
                # 첫 번째는 •로 변경
                summary_with_bullet = summary.replace("□", "•", 1)
                markdown += f"{summary_with_bullet}\n"
            else:
                # 나머지는 ◦로 변경
                summary_with_bullet = summary.replace("□", "◦", 1)
                markdown += f"{summary_with_bullet}\n"
        
        markdown += "\n"
        
        # 종합 표 생성 (제공된 형식대로)
        markdown += f"<{year}년 {quarter}/{4 if quarter == 4 else quarter}분기 주요 지역경제 지표>\n"
        markdown += "(%)\n"
        
        # 표 생성 (제공된 형식대로 - 공백으로 구분된 텍스트 표)
        if all_index_data and regional_summaries:
            # 지수명 목록 생성 (실제 카테고리 값 사용)
            index_names = []
            index_display_names = []
            for item in regional_summaries:
                index_name = item['index_name']
                # 표시용 이름 - 실제 카테고리 값 그대로 사용
                display_name = index_name  # 실제 카테고리 값 그대로 사용 (예: "광공업생산", "서비스업생산")
                index_names.append(index_name)
                index_display_names.append(display_name)
            
            # 표 헤더 생성 (공백으로 구분)
            header = " ".join(index_display_names)
            markdown += f"{header}\n"
            
            # 모든 지역 수집
            all_regions_set = set()
            for index_name in all_index_data:
                all_regions_set.update(all_index_data[index_name].keys())
            
            # 지역 순서 정의
            korean_regions_order = [
                '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
                '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주', '전국'
            ]
            
            # 지역 정렬
            sorted_regions = []
            for region in korean_regions_order:
                if region in all_regions_set:
                    sorted_regions.append(region)
            for region in all_regions_set:
                if region not in sorted_regions:
                    sorted_regions.append(region)
            
            # 각 지역별 행 생성 (공백으로 구분, 지역명은 한 글자씩 띄워서)
            for region_name in sorted_regions:
                # 지역명을 한 글자씩 띄워서 표시 (예: "서울" -> "서 울")
                if len(region_name) == 2:
                    region_display = region_name[0] + " " + region_name[1]
                else:
                    region_display = region_name
                
                row_parts = [region_display]
                for item in regional_summaries:
                    index_name = item['index_name']
                    change_rate = all_index_data.get(index_name, {}).get(region_name, None)
                    if change_rate is not None:
                        row_parts.append(f"{change_rate:.1f}")
                    else:
                        row_parts.append("-")
                markdown += " ".join(row_parts) + "\n"
            
            print(f"DEBUG: 표 생성 완료 - {len(sorted_regions)}개 지역, {len(index_names)}개 지수")
        else:
            print(f"DEBUG: 표 생성 실패 - all_index_data: {bool(all_index_data)}, regional_summaries: {len(regional_summaries)}")
            markdown += "표를 생성할 수 없습니다.\n"
        
        print(f"DEBUG: generate_analysis_summary 완료 - 마크다운 길이: {len(markdown)}")
        return markdown
    
    except Exception as e:
        import traceback
        error_msg = f"# 분석 결과\n\n중간 산출물 생성 중 오류가 발생했습니다.\n\n오류: {str(e)}\n\n"
        print(f"DEBUG: generate_analysis_summary 전체 오류: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        return error_msg


def generate_markdown(analysis_results: List[Dict], total_rows: int, total_columns: int, df: Optional[pd.DataFrame] = None) -> str:
    """분석 결과를 바탕으로 OCR PDF 형식에 맞춘 마크다운 보도자료를 생성합니다 (최종 산출물)."""
    now = datetime.now()
    
    # 안전한 검사
    if not analysis_results:
        analysis_results = []
    if not isinstance(analysis_results, list):
        analysis_results = []
    
    # 최대 5개 결과만 포함
    limited_results = analysis_results[:5] if analysis_results else []
    
    # 엑셀 데이터에서 숫자 추출 (분기, 년도 등 기본 정보)
    year = now.year
    month = now.month
    quarter = (month - 1) // 3 + 1
        
    # 요일 계산
    weekday_kr = ['월', '화', '수', '목', '금', '토', '일']
    weekday = weekday_kr[now.weekday()]
    
    # 보도자료 헤더
    markdown = f"""보도자료
보도시점 {year}. {month:02d}. {now.day:02d}.({weekday}) {now.hour:02d}:{now.minute:02d} 배포 {year}. {month:02d}. {now.day:02d}.({weekday}) {now.hour:02d}:{now.minute:02d}
{year}년 {quarter}/{4 if quarter == 4 else quarter}분기 지역경제동향
담당 부서 경제통계국 책임자 과 장 정선경(042-481-2206)
소득통계과 담당자 사무관 정언진(042-481-2226)
일 러 두 기
 지역발전에 대한 관심이 높아지면서 지역별 경제지표 및 그 동향분석에
대한 수요가 증가하고 있습니다.
- 이에 국가데이터처는 지역경제에 대한 이해를 돕고 지역정책 수립 및 추진
지원을 위해 2010년부터 지역별 주요 경제지표를 수록한 『지역경제동향』을
매분기별로 작성하여 제공하고 있습니다.
▢▢▢ 이 보도자료는 생산, 소비, 투자(건설수주), 물가, 고용, 국내 인구이동
및 수출입(관세청의 통관자료)을 지역별로 종합‧분석한 것입니다.
- 생산, 소비, 투자, 수출입 관련 지표는 아래의 기준으로 작성
· 불변지수 : 광공업생산, 서비스업생산, 소매판매
· 경상금액 : 건설수주, 수출·수입
< 통계부문별 담당자 연락처 >
부문 통계명 담당부서 전화번호
광업제조업동향조사 산업동향과 ☎ 042)481-2161
생 산
서비스업동향조사 서비스업동향과 ☎ 042)481-2190
소 비 서비스업동향조사 서비스업동향과 ☎ 042)481-2197
건 설 건설경기동향조사 산업동향과 ☎ 042)481-2158
물 가 소비자물가조사 물가동향과 ☎ 042)481-2531
고 용 경제활동인구조사 고용통계과 ☎ 042)481-2265
인구이동 국내인구이동통계 인구추계팀 ☎ 042)481-2514
수출입 무역통계 관세청 정보데이터기획담당관 ☎ 042)481-7845
- 지역 소매판매의 포괄범위는 백화점, 대형마트, 면세점, 슈퍼·잡화점·
편의점, 승용차·연료소매점, 전문소매점이며, 무점포소매는 제외
▢▢▢ 본문에 수록된 자료는 국가데이터처 홈페이지(http://mods.go.kr) 및
국가통계포털(http://kosis.kr)을 통해 이용할 수 있습니다.
※ 통계표의 'p'는 잠정값, '-'는 해당 수치가 없음을 의미합니다.
목 차
Ⅰ. {year}년 {quarter}/{4 if quarter == 4 else quarter}분기 지역경제동향(요약) ·······························1
Ⅱ. 부문별 지역경제동향 ·························································8
1. 생산 ·······························································································8
2. 소비·건설 ···················································································10
3. 수출입 ·························································································12
4. 고용 ·····························································································14
5. 물가 ·····························································································16
6. 국내 인구이동 ···········································································17

{year}년 {quarter}/{4 if quarter == 4 else quarter}분기 지역경제동향
Ⅰ 요약

"""
    
    # 분석 결과에서 주요 내용 추출하여 요약 형식으로 작성 (OCR PDF 형식)
    # 지역별 요약을 우선적으로 수집
    regional_summaries = []
    other_summaries = []
    
    for idx, result in enumerate(limited_results):
        try:
            title = result.get('title', '')
            description = result.get('description', '')
            insights = result.get('insights', [])
            regional_summary = result.get('regionalSummary', '')
            
            # 지역별 요약이 있으면 우선 사용 (빈 문자열이 아닌 경우)
            if regional_summary and regional_summary.strip():
                regional_summaries.append(regional_summary)
            else:
                # 제목에서 항목명 추출 (더 정확하게)
                item_name = title.replace(' 변화량 분석', '')
                # "지수"가 없으면 추가하지 않음 (이미 포함되어 있을 수 있음)
                if item_name and not item_name.endswith('지수') and '지수' not in item_name:
                    # 숫자만 있는 경우 "항목 {숫자} 지수"로 표시
                    if item_name.strip().isdigit():
                        item_name = f"항목 {item_name} 지수"
                    else:
                        item_name = f"{item_name} 지수"
                
                # description에서 숫자와 트렌드 추출
                trend_word = "증가" if "상승" in description or "증가" in description else "감소" if "하락" in description or "감소" in description else "유지"
                
                # 숫자 추출 (퍼센트 값만 추출, 비정상적으로 큰 값 제외)
                try:
                    numbers = re.findall(r'전기\([^)]+\) 대비 (\d+(?:\.\d+)?)%', description)
                    if not numbers:
                        numbers = re.findall(r'(\d+(?:\.\d+)?)%', description)
                    # 비정상적으로 큰 값 제외 (10000% 이상)
                    valid_numbers = []
                    for n in numbers:
                        try:
                            num_val = float(n)
                            if num_val < 10000:
                                valid_numbers.append(n)
                        except (ValueError, TypeError):
                            continue
                    rate = valid_numbers[0] if valid_numbers else "0"
                except Exception:
                    rate = "0"
                
                # OCR PDF 형식에 맞춘 요약 작성
                particle = get_subject_particle(item_name)
                other_summaries.append(f"□□□ {item_name}{particle} 전년동분기대비 {rate}% {trend_word}")
        except Exception as e:
            print(f"DEBUG: 요약 생성 중 오류 (항목 {idx}): {str(e)}")
            continue
    
    # 지역별 요약을 먼저 출력 (첫 번째는 □, 나머지는 ◦)
    for idx, regional_summary in enumerate(regional_summaries):
        try:
            if idx == 0:
                markdown += f"{regional_summary}\n"
            else:
                # ◦로 변경 (두 번째부터)
                summary_with_bullet = regional_summary.replace("□", "◦", 1)
                markdown += f"{summary_with_bullet}\n"
        except Exception as e:
            print(f"DEBUG: 지역별 요약 출력 중 오류: {str(e)}")
            continue
    
    # 지역별 요약이 없는 항목들은 그대로 출력
    for summary in other_summaries:
        try:
            markdown += f"{summary}\n"
        except Exception as e:
            print(f"DEBUG: 요약 출력 중 오류: {str(e)}")
            continue
    
    markdown += "\n"
    
    # 주요 지역경제 지표 테이블 (OCR PDF 형식) - 지역별 종합 표
    markdown += f"<{year}년 {quarter}/{4 if quarter == 4 else quarter}분기 주요 지역경제 지표>\n"
    markdown += "(전년동분기비, %, %p)\n\n"
    
    # 모든 지수의 지역별 데이터를 수집
    all_regional_data = {}  # {지역명: {지수명: 변화율}}
    index_names = []  # 지수명 목록 (순서 유지)
    
    for result in limited_results:
        try:
            regional_table = result.get('regionalTable', '')
            regional_summary = result.get('regionalSummary', '')
            
            # regionalSummary에서 지수명 추출
            if regional_summary and regional_summary.strip():
                # "□ {지수명}은" 또는 "◦ {지수명}은" 패턴에서 지수명 추출
                match = re.search(r'[□◦]\s*([^은는이가을를]+?)(?:은|는|이|가|을|를)', regional_summary)
                if match:
                    index_name = match.group(1).strip()
                    if index_name not in index_names:
                        index_names.append(index_name)
                    
                    # regionalTable에서 지역별 데이터 추출
                    if regional_table and regional_table.strip():
                        # 표 형식에서 데이터 추출: "| 지역명 | 변화율 | 최신값 |"
                        lines = regional_table.strip().split('\n')
                        for line in lines:
                            if '|' in line and not line.strip().startswith('|--'):
                                parts = [p.strip() for p in line.split('|') if p.strip()]
                                if len(parts) >= 2:
                                    region_name = parts[0]
                                    try:
                                        change_rate = float(parts[1].replace('%', '').strip())
                                        if region_name not in all_regional_data:
                                            all_regional_data[region_name] = {}
                                        all_regional_data[region_name][index_name] = change_rate
                                    except (ValueError, TypeError):
                                        continue
        except Exception as e:
            print(f"DEBUG: 지역별 데이터 수집 중 오류 (항목 무시): {str(e)}")
            continue
    
    # regionalSummary가 없는 경우, analyze_regional_data_by_index를 직접 호출하여 데이터 수집
    if not all_regional_data and df is not None:
        try:
            # 컬럼 자동 감지 (analyze_excel_data와 동일한 로직)
            category_column = None
            region_column = None
            time_columns = []
            
            # 카테고리 열 찾기
            for col in df.columns:
                col_str = str(col).strip().lower()
                if any(keyword in col_str for keyword in ['항목', '카테고리', 'category', '지수', 'index', '구분']):
                    category_column = col
                    break
            
            # 지역 열 찾기
            for col in df.columns:
                col_str = str(col).strip().lower()
                if any(keyword in col_str for keyword in ['지역', '시도', 'region', '시·도', '시도명']):
                    region_column = col
                    break
            
            # 시간 열 찾기 (숫자형 또는 날짜 형식)
            for col in df.columns:
                if col == category_column or col == region_column:
                    continue
                # 숫자형이거나 날짜 형식인 열
                if pd.api.types.is_numeric_dtype(df[col]) or '년' in str(col) or '분기' in str(col) or '월' in str(col):
                    time_columns.append(col)
            
            # 시간 열이 없으면 모든 숫자형 열을 시간 열로 간주
            if not time_columns:
                for col in df.columns:
                    if col != category_column and col != region_column:
                        if pd.api.types.is_numeric_dtype(df[col]):
                            time_columns.append(col)
            
            for result in limited_results:
                try:
                    title = result.get('title', '')
                    item_name = title.replace(' 변화량 분석', '').strip()
                    
                    # 실제 카테고리 값 찾기
                    if category_column and item_name:
                        matching_rows = df[df[category_column].astype(str).str.contains(item_name, na=False, case=False)]
                        if not matching_rows.empty:
                            category_val = str(matching_rows.iloc[0][category_column]).strip()
                            if category_val and category_val not in ['nan', 'NaN', '', '-']:
                                item_name = category_val
                    
                    # 지역별 분석 수행
                    regional_analysis = analyze_regional_data_by_index(df, item_name, category_column, region_column, time_columns)
                    if regional_analysis and regional_analysis.get('regions'):
                        index_name_clean = format_item_name(item_name)
                        if index_name_clean not in index_names:
                            index_names.append(index_name_clean)
                        
                        for region_data in regional_analysis['regions']:
                            region_name = region_data['name']
                            change_rate = region_data['change_rate']
                            if region_name not in all_regional_data:
                                all_regional_data[region_name] = {}
                            all_regional_data[region_name][index_name_clean] = change_rate
                except Exception as e:
                    print(f"DEBUG: 지역별 분석 중 오류 (항목 무시): {str(e)}")
                    continue
        except Exception as e:
            print(f"DEBUG: 지역별 데이터 수집 중 오류: {str(e)}")
    
    # 표 생성 (지역별 종합 표)
    if all_regional_data and index_names:
        # 표 헤더 생성
        header = "| 지역 |"
        separator = "|------|"
        for idx_name in index_names:
            header += f" {idx_name} |"
            separator += "------|"
        markdown += header + "\n"
        markdown += separator + "\n"
        
        # 지역별로 행 생성 (정렬된 순서)
        # 한국의 시도 순서 (17개 시도 + 전국)
        korean_regions_order = [
            '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
            '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주', '전국'
        ]
        
        # 정렬된 지역 목록 생성
        sorted_regions = []
        for region in korean_regions_order:
            if region in all_regional_data:
                sorted_regions.append(region)
        # 목록에 없는 지역 추가
        for region in all_regional_data:
            if region not in sorted_regions:
                sorted_regions.append(region)
        
        # 각 지역별로 행 생성
        for region_name in sorted_regions:
            row = f"| {region_name} |"
            for idx_name in index_names:
                change_rate = all_regional_data[region_name].get(idx_name, None)
                if change_rate is not None:
                    # 소수점 첫째 자리까지 표시
                    row += f" {change_rate:.1f} |"
                else:
                    row += " - |"
            markdown += row + "\n"
    else:
        # 데이터가 없는 경우 기본 형식 유지
        markdown += "| 지역 | 지수 | 변화율(%) |\n"
        markdown += "|------|------|----------|\n"
        markdown += "| 데이터 없음 | - | - |\n"
    
    markdown += "\n"
    
    # 부문별 지역경제동향
    markdown += """Ⅱ. 부문별 지역경제동향

1. 생산

"""
    
    # 각 분석 결과를 상세히 기술 (OCR PDF 형식)
    for i, result in enumerate(limited_results, 1):
        try:
            title = result.get('title', '')
            description = result.get('description', '')
            insights = result.get('insights', [])
            regional_summary = result.get('regionalSummary', '')
            regional_table = result.get('regionalTable', '')
            
            # 제목에서 항목명 추출 (더 정확하게)
            item_name = title.replace(' 변화량 분석', '')
            # "지수"가 없으면 추가하지 않음 (이미 포함되어 있을 수 있음)
            if item_name and not item_name.endswith('지수') and '지수' not in item_name:
                # 숫자만 있는 경우 "항목 {숫자} 지수"로 표시
                if item_name.strip().isdigit():
                    item_name = f"항목 {item_name} 지수"
                else:
                    item_name = f"{item_name} 지수"
            
            markdown += f"□□□ ({item_name}) {description}\n\n"
            
            # 지역별 요약 정보 추가
            if regional_summary and regional_summary.strip():
                markdown += f"{regional_summary}\n\n"
            
            # 지역별 표 추가
            if regional_table and regional_table.strip():
                markdown += f"{regional_table}\n\n"
            
            if insights:
                for insight in insights[:2]:  # 최대 2개 인사이트
                    try:
                        # 비정상적으로 큰 퍼센트 값 제거
                        cleaned_insight = insight.replace('【전기대비】', '').replace('【전년동기대비】', '').strip()
                        # 비정상적으로 큰 숫자 제거 (10000% 이상)
                        cleaned_insight = re.sub(r'\d{5,}(?:\.\d+)?%', '', cleaned_insight)
                        cleaned_insight = re.sub(r'\s+', ' ', cleaned_insight).strip()
                        if cleaned_insight:
                            markdown += f"◦◦◦ {cleaned_insight}\n"
                    except Exception:
                        continue
                markdown += "\n"
        except Exception as e:
            print(f"DEBUG: 상세 섹션 생성 중 오류 (항목 {i} 무시): {str(e)}")
            continue
    
    markdown += f"\n*본 보도자료는 {now.strftime('%Y년 %m월 %d일')}에 자동 생성되었습니다.*\n"
    
    return markdown


@app.get("/")
async def root():
    return {"message": "지역경제동향 보도자료 생성 API", "status": "running"}


@app.post("/api/upload")
async def upload_file(
    file: UploadFile = File(...), 
    use_template: bool = Query(False, description="템플릿 사용 여부")
):
    """
    엑셀 파일을 업로드하고 분석합니다.
    
    Args:
        file: 업로드할 엑셀 파일
        use_template: True이면 템플릿을 사용하여 보도자료 생성
    """
    try:
        print(f"DEBUG: 파일 업로드 요청 수신 - 파일명: {file.filename}, 크기: {file.size if hasattr(file, 'size') else '알 수 없음'}")
        
        # 파일 확장자 확인
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일명이 없습니다.")
        
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            raise HTTPException(status_code=400, detail="엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.")
        
        # 파일 읽기
        print("DEBUG: 파일 내용 읽는 중...")
        contents = await file.read()
        print(f"DEBUG: 파일 크기: {len(contents)} bytes")
        
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="업로드된 파일이 비어있습니다.")
        
        # 엑셀 파일 파싱 - 모든 시트 확인하여 숫자 데이터가 있는 시트 찾기
        try:
            print("DEBUG: 엑셀 파일 파싱 중...")
            
            # 먼저 모든 시트 이름 확인
            excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
            sheet_names = excel_file.sheet_names
            print(f"DEBUG: 엑셀 파일의 시트 목록: {sheet_names}")
            
            # 각 시트를 확인하여 숫자 데이터가 있는 시트 찾기 (첫 번째 시트 제외)
            best_df = None
            best_sheet = None
            max_numeric_score = 0
            
            # 첫 번째 시트는 제외하고 시작 (인덱스 시트일 가능성이 높음)
            sheets_to_check = sheet_names[1:] if len(sheet_names) > 1 else sheet_names
            print(f"DEBUG: 확인할 시트 목록 (첫 번째 시트 제외): {sheets_to_check[:10]}... (총 {len(sheets_to_check)}개)")
            
            for sheet_name in sheets_to_check:
                try:
                    # 헤더 없이 읽기
                    df_test = pd.read_excel(io.BytesIO(contents), sheet_name=sheet_name, header=None, engine='openpyxl')
                    df_test = df_test.dropna(how='all').dropna(axis=1, how='all')
                    
                    if df_test.empty:
                        continue
                    
                    # 숫자 데이터 점수 계산 - 매우 단순하고 확실한 방법
                    numeric_score = 0
                    numeric_columns_found = []
                    
                    # 모든 열을 확인
                    for col in df_test.columns:
                        # 1. 숫자형 dtype 확인 (가장 확실)
                        if pd.api.types.is_numeric_dtype(df_test[col]):
                            valid_count = df_test[col].notna().sum()
                            numeric_score += valid_count * 10  # 숫자형 열은 높은 점수
                            numeric_columns_found.append(col)
                            continue
                        
                        # 2. 전체 열을 숫자로 변환 시도
                        try:
                            if df_test[col].dtype == 'object':
                                # 문자열 정리
                                cleaned = df_test[col].astype(str)
                                cleaned = cleaned.str.replace(',', '', regex=False)
                                cleaned = cleaned.str.replace(' ', '', regex=False)
                                cleaned = cleaned.str.replace('(', '', regex=False)
                                cleaned = cleaned.str.replace(')', '', regex=False)
                                cleaned = cleaned.str.strip()
                                cleaned = cleaned.replace(['', '-', 'p', 'P', 'O', 'o', 'nan', 'NaN', 'None', 'NULL'], pd.NA)
                            else:
                                cleaned = df_test[col]
                            
                            converted = pd.to_numeric(cleaned, errors='coerce')
                            valid_count = converted.notna().sum()
                            
                            if valid_count > 0:
                                numeric_score += valid_count
                                numeric_columns_found.append(col)
                        except:
                            pass
                    
                    if numeric_score > max_numeric_score:
                        max_numeric_score = numeric_score
                        best_df = df_test
                        best_sheet = sheet_name
                        print(f"DEBUG: 시트 '{sheet_name}' 선택됨 (점수: {numeric_score}, 숫자형 열: {len(numeric_columns_found)}개)")
                    
                except Exception as e:
                    print(f"DEBUG: 시트 '{sheet_name}' 읽기 실패: {str(e)}")
                    continue
            
            # 숫자 데이터가 있는 시트를 찾지 못한 경우
            if best_df is None or max_numeric_score == 0:
                # 모든 시트를 다시 확인 (첫 번째 포함)
                print("DEBUG: 첫 번째 시트 제외 후 숫자 데이터를 찾지 못했습니다. 모든 시트 재확인...")
                for sheet_name in sheet_names:
                    try:
                        df_test = pd.read_excel(io.BytesIO(contents), sheet_name=sheet_name, header=None, engine='openpyxl')
                        df_test = df_test.dropna(how='all').dropna(axis=1, how='all')
                        
                        if df_test.empty:
                            continue
                        
                        # 숫자형 열이 하나라도 있으면 선택
                        for col in df_test.columns:
                            if pd.api.types.is_numeric_dtype(df_test[col]):
                                if df_test[col].notna().sum() > 0:
                                    best_df = df_test
                                    best_sheet = sheet_name
                                    print(f"DEBUG: 숫자형 열이 있는 시트 발견: '{sheet_name}' (열: {col})")
                                    break
                        
                        if best_df is not None:
                            break
                    except:
                        continue
                
                # 여전히 찾지 못했다면 에러
                if best_df is None:
                    raise HTTPException(status_code=400, detail="엑셀 파일에서 숫자 데이터가 있는 시트를 찾을 수 없습니다. 숫자 데이터가 포함된 시트가 있는지 확인해주세요.")
            
            print(f"DEBUG: 선택된 시트: '{best_sheet}' (숫자 점수: {max_numeric_score})")
            df_raw = best_df
            
            if df_raw.empty:
                raise HTTPException(status_code=400, detail="엑셀 파일에 유효한 데이터가 없습니다.")
            
            # 헤더 행 찾기 (첫 몇 행 중에서)
            header_row = None
            for i in range(min(5, len(df_raw))):
                text_count = 0
                numeric_count = 0
                for val in df_raw.iloc[i]:
                    if pd.notna(val):
                        if isinstance(val, str):
                            text_count += 1
                        elif isinstance(val, (int, float)):
                            numeric_count += 1
                
                # 텍스트가 많고 숫자가 적으면 헤더로 간주
                if text_count > numeric_count and text_count >= len(df_raw.columns) * 0.3:
                    header_row = i
                    print(f"DEBUG: {i}번째 행을 헤더로 인식 (텍스트: {text_count}, 숫자: {numeric_count})")
                    break
            
            # 헤더가 있으면 재파싱, 없으면 그대로 사용
            if header_row is not None:
                print(f"DEBUG: 헤더 행 {header_row}로 재파싱...")
                df = pd.read_excel(io.BytesIO(contents), sheet_name=best_sheet, header=header_row, engine='openpyxl')
                # 빈 행과 열 제거
                df = df.dropna(how='all').dropna(axis=1, how='all')
                print(f"DEBUG: 헤더 포함 파싱 완료 - 행: {len(df)}, 열: {len(df.columns)}")
            else:
                print("DEBUG: 헤더를 찾지 못했습니다. 원본 데이터 사용...")
                df = df_raw
                
        except Exception as e:
            print(f"DEBUG: 엑셀 파일 파싱 오류: {str(e)}")
            # 다른 방법으로 시도
            try:
                print("DEBUG: 다른 방법으로 파싱 시도...")
                df = pd.read_excel(io.BytesIO(contents), sheet_name=0, engine='openpyxl')
                # 빈 행과 열 제거
                df = df.dropna(how='all').dropna(axis=1, how='all')
                print(f"DEBUG: 기본 파싱 완료 - 행: {len(df)}, 열: {len(df.columns)}")
            except Exception as e2:
                print(f"DEBUG: 두 번째 파싱 시도도 실패: {str(e2)}")
                raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e2)}")
        
        if df.empty:
            raise HTTPException(status_code=400, detail="엑셀 파일에 유효한 데이터가 없습니다.")
        
        # 템플릿 사용 여부에 따라 처리
        if use_template:
            try:
                # 템플릿 로드
                template_text, variable_map = load_template()
                
                # 엑셀 데이터를 템플릿에 매핑
                final_press_release = map_excel_to_template(df, template_text, variable_map)
                
                return {
                    "success": True,
                    "message": "보도자료 생성 완료",
                    "markdown": final_press_release,
                    "used_template": True
                }
            except FileNotFoundError as e:
                raise HTTPException(status_code=404, detail=str(e))
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"템플릿 처리 오류: {str(e)}")
        else:
            # 기존 분석 로직
            try:
                analysis_data = analyze_excel_data(df)
                
                # 분석 결과 요약 생성 (중간 산출물)
                analysis_summary = ""
                try:
                    print("DEBUG: analysis_summary 생성 시작...")
                    analysis_summary = generate_analysis_summary(
                        analysis_data.get("analysisResults", []),
                        df
                    )
                    print(f"DEBUG: analysis_summary 생성 완료 - 길이: {len(analysis_summary) if analysis_summary else 0}")
                    if not analysis_summary or len(analysis_summary.strip()) < 10:
                        print("DEBUG: analysis_summary가 너무 짧음, 기본값 사용")
                        analysis_summary = "# 분석 결과\n\n데이터 분석 중...\n"
                except Exception as e:
                    import traceback
                    print(f"DEBUG: 분석 결과 요약 생성 오류: {str(e)}")
                    print(f"DEBUG: 트레이스백: {traceback.format_exc()}")
                    analysis_summary = f"# 분석 결과\n\n분석 결과 요약 생성 중 오류가 발생했습니다.\n\n오류: {str(e)}\n"
                
                # 전체 보도자료 생성 (최종 산출물)
                full_press_release = ""
                try:
                    full_press_release = generate_markdown(
                        analysis_data.get("analysisResults", []),
                        analysis_data.get("totalRows", 0),
                        analysis_data.get("totalColumns", 0),
                        df
                    )
                except Exception as e:
                    import traceback
                    error_msg = f"전체 보도자료 생성 오류: {str(e)}\n{traceback.format_exc()}"
                    print(f"DEBUG: {error_msg}")
                    full_press_release = "# 보도자료\n\n전체 보도자료 생성 중 오류가 발생했습니다.\n"
                
                print(f"DEBUG: 반환 데이터 - analysisSummary 길이: {len(analysis_summary) if analysis_summary else 0}")
                
                result = {
                    "success": True,
                    "message": "분석 완료",
                    "analysisResults": analysis_data.get("analysisResults", []),
                    "analysisSummary": analysis_summary,
                    "fullPressRelease": full_press_release,
                    "used_template": False
                }
                
                # analysisSummary가 없거나 비어있으면 기본값 설정
                if not result.get("analysisSummary") or len(result.get("analysisSummary", "").strip()) < 10:
                    result["analysisSummary"] = "# 분석 결과\n\n데이터를 분석하는 중입니다...\n"
                    print("DEBUG: analysisSummary가 비어있어 기본값으로 설정")
                
                return result
            except Exception as e:
                import traceback
                error_msg = f"데이터 분석 오류: {str(e)}\n{traceback.format_exc()}"
                print(f"DEBUG: {error_msg}")
                # 더 자세한 에러 정보 반환
                import sys
                exc_type, exc_value, exc_tb = sys.exc_info()
                error_detail = f"{exc_type.__name__}: {str(exc_value)}"
                if exc_tb:
                    tb_lines = traceback.format_tb(exc_tb)
                    error_detail += f"\n{tb_lines[-1].strip()}"  # 마지막 트레이스백 라인만
                raise HTTPException(status_code=500, detail=f"데이터 분석 중 오류가 발생했습니다: {error_detail}")
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


@app.post("/api/create-template")
async def create_template(request: Dict[str, Any]):
    """
    보도자료 텍스트를 받아서 템플릿을 생성합니다.
    
    Request body:
    {
        "press_release": "보도자료 텍스트"
    }
    """
    try:
        press_release_text = request.get("press_release", "")
        
        if not press_release_text:
            raise HTTPException(status_code=400, detail="보도자료 텍스트가 필요합니다.")
        
        # 템플릿 생성
        template = create_press_release_template(press_release_text)
        
        return {
            "success": True,
            "message": "템플릿 생성 완료",
            "template": template
        }
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


@app.post("/api/analyze-regional")
async def analyze_regional(
    file: UploadFile = File(...),
    index_names: Optional[str] = Query(None, description="분석할 지수명들 (쉼표로 구분)")
):
    """
    엑셀 파일에서 지역별 데이터를 분석하여 특정 형식으로 출력합니다.
    
    Args:
        file: 업로드할 엑셀 파일
        index_names: 분석할 지수명들 (쉼표로 구분, 예: "광공업생산,서비스업생산,소비")
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일명이 없습니다.")
        
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            raise HTTPException(status_code=400, detail="엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.")
        
        # 파일 읽기
        contents = await file.read()
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="업로드된 파일이 비어있습니다.")
        
        # 엑셀 파일 파싱
        try:
            print(f"DEBUG: 엑셀 파일 읽기 시작 - 파일명: {file.filename}, 크기: {len(contents)} bytes")
            
            # 파일 확장자에 따라 엔진 선택
            if file.filename.endswith('.xls'):
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except:
                    try:
                        excel_file = pd.ExcelFile(io.BytesIO(contents), engine='xlrd')
                    except Exception as e:
                        raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다. .xls 파일은 xlrd 라이브러리가 필요합니다: {str(e)}")
            else:
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except Exception as e:
                    raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
            
            sheet_names = excel_file.sheet_names
            print(f"DEBUG: 엑셀 파일 시트 목록 ({len(sheet_names)}개): {sheet_names}")
            
            # 숫자 데이터가 있는 시트 찾기
            best_df = None
            best_sheet = None
            max_numeric_score = 0
            
            for sheet_name in sheet_names:
                try:
                    df_test = pd.read_excel(io.BytesIO(contents), sheet_name=sheet_name, header=None, engine='openpyxl')
                    df_test = df_test.dropna(how='all').dropna(axis=1, how='all')
                    
                    if df_test.empty:
                        continue
                    
                    numeric_score = 0
                    for col in df_test.columns:
                        if pd.api.types.is_numeric_dtype(df_test[col]):
                            numeric_score += df_test[col].notna().sum() * 10
                        else:
                            try:
                                cleaned = df_test[col].astype(str).str.replace(',', '').str.replace(' ', '')
                                converted = pd.to_numeric(cleaned, errors='coerce')
                                numeric_score += converted.notna().sum()
                            except:
                                pass
                    
                    if numeric_score > max_numeric_score:
                        max_numeric_score = numeric_score
                        best_df = df_test
                        best_sheet = sheet_name
                except:
                    continue
            
            if best_df is None:
                # 첫 번째 시트 사용
                best_df = pd.read_excel(io.BytesIO(contents), sheet_name=0, header=None, engine='openpyxl')
                best_df = best_df.dropna(how='all').dropna(axis=1, how='all')
            
            # 헤더 행 찾기
            header_row = None
            for i in range(min(5, len(best_df))):
                text_count = sum(1 for val in best_df.iloc[i] if pd.notna(val) and isinstance(val, str))
                numeric_count = sum(1 for val in best_df.iloc[i] if pd.notna(val) and isinstance(val, (int, float)))
                
                if text_count > numeric_count and text_count >= len(best_df.columns) * 0.3:
                    header_row = i
                    break
            
            if header_row is not None:
                df = pd.read_excel(io.BytesIO(contents), sheet_name=best_sheet, header=header_row, engine='openpyxl')
                df = df.dropna(how='all').dropna(axis=1, how='all')
            else:
                df = best_df
                
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
        
        if df.empty:
            raise HTTPException(status_code=400, detail="엑셀 파일에 유효한 데이터가 없습니다.")
        
        # 지수명 목록 파싱
        if index_names:
            index_list = [name.strip() for name in index_names.split(',')]
        else:
            # 기본 지수명 목록
            index_list = ["광공업생산", "서비스업생산", "소비", "수출", "고용", "물가"]
        
        # 각 지수별로 지역 데이터 분석
        results = []
        summaries = []
        tables = []
        
        for index_name in index_list:
            try:
                regional_analysis = analyze_regional_data_by_index(df, index_name)
                if regional_analysis['regions']:
                    summary = format_regional_summary(regional_analysis)
                    table = generate_regional_table(regional_analysis)
                    
                    summaries.append(summary)
                    tables.append({
                        'index_name': index_name,
                        'table': table
                    })
                    results.append(regional_analysis)
            except Exception as e:
                print(f"DEBUG: {index_name} 분석 중 오류: {str(e)}")
                continue
        
        # 최종 출력 형식
        output = "\n".join(summaries)
        output += "\n\n"
        
        # 표 추가
        for table_data in tables:
            output += f"### {table_data['index_name']}\n\n"
            output += table_data['table']
            output += "\n\n"
        
        return {
            "success": True,
            "message": "지역별 분석 완료",
            "summaries": summaries,
            "tables": tables,
            "output": output,
            "raw_data": results
        }
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


def extract_regional_summary_table(df: pd.DataFrame) -> Optional[Dict[str, Any]]:
    """
    엑셀 데이터프레임에서 지역경제동향 요약 테이블을 추출합니다.
    
    요약 테이블 형식:
    - 시도별 6개 지표: 광공업생산, 서비스업생산, 소매판매, 수출, 고용률, 소비자물가
    - 17개 시도 + 전국 = 18개 행
    
    Args:
        df: 엑셀 데이터프레임
        
    Returns:
        {
            'regions': [
                {
                    'name': '서울',
                    'manufacturing': -8.6,
                    'service': 6.1,
                    'retail': -2.7,
                    'export': -2.8,
                    'employment': 0.5,
                    'price': 1.9
                },
                ...
            ],
            'national': {
                'manufacturing': 5.8,
                'service': 3.1,
                'retail': 1.5,
                'export': 6.5,
                'employment': 0.2,
                'price': 2.0
            }
        }
    """
    # 시도명 리스트 (띄어쓰기 제거한 형태와 원본 형태 모두 지원)
    region_names = [
        '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
        '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'
    ]
    
    # 지표명 매핑 (정확한 매칭을 위해 다양한 형태 지원)
    indicator_mappings = {
        'manufacturing': ['광공업생산', '광공업', '제조업생산', '제조업'],
        'service': ['서비스업생산', '서비스업', '서비스'],
        'retail': ['소매판매', '소비', '소매'],
        'export': ['수출'],
        'employment': ['고용률', '고용'],
        'price': ['소비자물가', '물가']
    }
    
    # 지표 순서 (헤더 행에서 찾을 때 순서대로)
    indicator_order = ['manufacturing', 'service', 'retail', 'export', 'employment', 'price']
    
    # 모든 행을 문자열로 변환하여 검색 (공백 제거 후 비교)
    def clean_text(val):
        if pd.isna(val):
            return ""
        return str(val).replace(' ', '').replace('\n', '').strip()
    
    # 헤더 행 찾기 - 지표명이 모두 포함된 행
    header_row_idx = None
    for row_idx in range(min(20, len(df))):
        row_values = [clean_text(df.iloc[row_idx, col]) for col in range(min(len(df.columns), 10))]
        row_text = ' '.join(row_values)
        
        # 모든 지표명이 포함되어 있는지 확인
        found_indicators = 0
        for indicator_key, indicator_names in indicator_mappings.items():
            for ind_name in indicator_names:
                if ind_name in row_text:
                    found_indicators += 1
                    break
        
        # 최소 4개 이상 지표명이 있어야 함
        if found_indicators >= 4:
            header_row_idx = row_idx
            break
    
    if header_row_idx is None:
        return None
    
    # 헤더 행에서 각 지표의 열 인덱스 찾기
    header_row = [clean_text(df.iloc[header_row_idx, col]) for col in range(len(df.columns))]
    header_text = ' '.join(header_row)
    indicator_col_indices = {}
    
    # 지표 순서대로 열 인덱스 찾기
    for indicator_key in indicator_order:
        indicator_names = indicator_mappings[indicator_key]
        for col_idx, header_val in enumerate(header_row):
            # 이미 매핑된 열은 제외
            if col_idx in indicator_col_indices.values():
                continue
            
            # 지표명이 헤더에 포함되어 있는지 확인
            for ind_name in indicator_names:
                if ind_name in header_val or ind_name in header_text:
                    indicator_col_indices[indicator_key] = col_idx
                    break
            if indicator_key in indicator_col_indices:
                break
    
    # 지표 순서로 정렬
    if len(indicator_col_indices) < 4:
        return None
    
    # 첫 번째 열이 지역명 열이라고 가정
    region_col_idx = 0
    
    # 지역별 데이터 추출
    regions_data = {}
    national_data = None
    region_order = []  # 발견된 순서대로 저장
    
    for row_idx in range(header_row_idx + 1, len(df)):
        if region_col_idx >= len(df.columns):
            break
            
        region_name_raw = str(df.iloc[row_idx, region_col_idx]).strip() if pd.notna(df.iloc[row_idx, region_col_idx]) else ""
        region_name = region_name_raw.replace(' ', '').replace('\n', '').strip()
        
        if not region_name or region_name in ['-', '합계', '소계', '', 'nan']:
            continue
        
        # 전국 데이터
        if '전국' in region_name:
            national_data = {}
            for indicator_key, col_idx in indicator_col_indices.items():
                if col_idx < len(df.columns):
                    val = df.iloc[row_idx, col_idx]
                    if pd.notna(val):
                        try:
                            if isinstance(val, str):
                                val = val.replace(',', '').replace(' ', '').strip()
                            national_data[indicator_key] = float(val)
                        except:
                            pass
            continue
        
        # 시도명 매칭 (띄어쓰기 무시)
        matched_region = None
        for region in region_names:
            if region in region_name or region_name in region:
                matched_region = region
                break
        
        if matched_region:
            if matched_region not in regions_data:
                regions_data[matched_region] = {}
                region_order.append(matched_region)
            
            for indicator_key, col_idx in indicator_col_indices.items():
                if col_idx < len(df.columns):
                    val = df.iloc[row_idx, col_idx]
                    if pd.notna(val):
                        try:
                            if isinstance(val, str):
                                val = val.replace(',', '').replace(' ', '').replace('%', '').strip()
                                if val == '' or val == '-':
                                    continue
                            regions_data[matched_region][indicator_key] = float(val)
                        except Exception as e:
                            # 변환 실패 시 무시
                            pass
    
    # 결과 구조화
    result = {
        'regions': []
    }
    
    # 시도별 데이터 추가 (원래 순서대로)
    for region in region_names:
        if region in regions_data:
            result['regions'].append({
                'name': region,
                'manufacturing': regions_data[region].get('manufacturing', None),
                'service': regions_data[region].get('service', None),
                'retail': regions_data[region].get('retail', None),
                'export': regions_data[region].get('export', None),
                'employment': regions_data[region].get('employment', None),
                'price': regions_data[region].get('price', None)
            })
    
    if national_data:
        result['national'] = national_data
    
    # 최소 10개 이상 시도 데이터가 있어야 유효한 것으로 판단
    return result if len(result['regions']) >= 10 else None


def extract_regional_data_from_sheet(df: pd.DataFrame, sheet_name: str, index_name: str) -> Optional[Dict[str, float]]:
    """
    특정 시트에서 지역별 전년동분기대비 변화율을 추출합니다.
    
    Args:
        df: 데이터프레임
        sheet_name: 시트 이름
        index_name: 지표명 (예: "광공업생산")
        
    Returns:
        {
            '서울': -8.6,
            '부산': -2.1,
            ...
            '전국': 5.8
        }
    """
    region_names = [
        '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
        '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'
    ]
    
    # 모든 값을 문자열로 변환하고 공백 제거
    def clean_text(val):
        if pd.isna(val):
            return ""
        return str(val).replace(' ', '').replace('\n', '').strip()
    
    def parse_numeric(val):
        """숫자 값을 파싱합니다."""
        if pd.isna(val):
            return None
        try:
            if isinstance(val, (int, float)):
                return float(val)
            val_str = str(val).replace(',', '').replace(' ', '').replace('%', '').strip()
            if val_str == '' or val_str == '-' or val_str == 'nan':
                return None
            return float(val_str)
        except:
            return None
    
    # 지역명 열 찾기 - 더 많은 행과 열을 확인
    region_col_idx = 0
    max_matches = 0
    
    # 더 많은 열과 행을 확인 (최대 20열, 최대 50행)
    for col_idx in range(min(20, len(df.columns))):
        sample_values = []
        for row_idx in range(min(50, len(df))):
            val = df.iloc[row_idx, col_idx]
            cleaned = clean_text(val)
            if cleaned:
                sample_values.append(cleaned)
        
        # 지역명 매칭 수 계산 (더 정확한 매칭)
        matches = 0
        for val in sample_values:
            for region in region_names:
                # 정확한 일치 또는 부분 일치
                if region == val or region in val or val in region:
                    matches += 1
                    break
        
        if matches > max_matches:
            max_matches = matches
            region_col_idx = col_idx
            print(f"DEBUG: {index_name} - 지역명 열 후보: {col_idx}, 매칭 수: {matches}")
    
    print(f"DEBUG: {index_name} - 최종 지역명 열: {region_col_idx}, 매칭 수: {max_matches}")
    
    # 매칭 기준을 낮춤 (최소 2개 이상이면 OK)
    if max_matches < 2:
        print(f"DEBUG: {index_name} - 지역명을 충분히 찾지 못했습니다. 매칭 수: {max_matches}")
        # 그래도 시도해봄
        if max_matches == 0:
            return None
    
    # 헤더 행 찾기 - 여러 전략 사용
    header_row_idx = None
    header_scores = []
    
    # 전략 1: 날짜/분기 정보가 있는 행 찾기
    for row_idx in range(min(20, len(df))):
        row_values = [clean_text(df.iloc[row_idx, col]) for col in range(min(len(df.columns), 30))]
        row_text = ' '.join(row_values)
        
        # 점수 계산
        score = 0
        date_patterns = [
            ('2025', 5), ('2024', 4), ('2023', 3), ('2022', 2),  # 년도에 가중치
            ('분기', 3), ('Q1', 2), ('Q2', 2), ('Q3', 2), ('Q4', 2),
            ('1/4', 2), ('2/4', 2), ('3/4', 2), ('4/4', 2),
            ('1월', 1), ('2월', 1), ('3월', 1), ('4월', 1), ('5월', 1), ('6월', 1),
            ('7월', 1), ('8월', 1), ('9월', 1), ('10월', 1), ('11월', 1), ('12월', 1)
        ]
        
        for pattern, weight in date_patterns:
            if pattern in row_text:
                score += weight
        
        # 숫자가 적은 행이 헤더일 가능성이 높음
        numeric_count = sum(1 for val in row_values[:10] if parse_numeric(val) is not None)
        if numeric_count < 3:  # 숫자가 적으면 헤더일 가능성 높음
            score += 5
        
        if score > 0:
            header_scores.append((row_idx, score, row_text[:100]))
    
    # 점수 높은 순으로 정렬
    if header_scores:
        header_scores.sort(key=lambda x: x[1], reverse=True)
        header_row_idx = header_scores[0][0]
        print(f"DEBUG: {index_name} - 헤더 행 발견 (점수: {header_scores[0][1]}): {header_row_idx}, 내용: {header_scores[0][2]}")
    else:
        # 전략 2: 첫 몇 행 중에서 텍스트가 많고 숫자가 적은 행
        for row_idx in range(min(5, len(df))):
            row_values = [clean_text(df.iloc[row_idx, col]) for col in range(min(len(df.columns), 10))]
            numeric_count = sum(1 for val in row_values if parse_numeric(val) is not None)
            text_count = sum(1 for val in row_values if val and parse_numeric(val) is None)
            
            if text_count > numeric_count and text_count >= 3:
                header_row_idx = row_idx
                print(f"DEBUG: {index_name} - 헤더 행 추정 (텍스트: {text_count}, 숫자: {numeric_count}): {row_idx}")
                break
    
    if header_row_idx is None:
        header_row_idx = 0
        print(f"DEBUG: {index_name} - 헤더 행을 찾지 못해 0번 행 사용")
    
    print(f"DEBUG: {index_name} - 헤더 행: {header_row_idx}")
    
    # 숫자 데이터가 있는 열 찾기 - 더 관대한 기준
    numeric_cols = []
    numeric_col_scores = []
    
    for col_idx in range(len(df.columns)):
        if col_idx == region_col_idx:
            continue
        
        # 숫자 데이터가 있는지 확인 (더 많은 행 확인)
        numeric_count = 0
        numeric_sum = 0
        for row_idx in range(header_row_idx + 1, min(header_row_idx + 50, len(df))):
            val = parse_numeric(df.iloc[row_idx, col_idx])
            if val is not None:
                numeric_count += 1
                numeric_sum += abs(val)
        
        # 숫자가 있는 열 점수 계산
        if numeric_count >= 3:  # 최소 3개 이상 숫자가 있어야 함 (기준 낮춤)
            score = numeric_count * 10 + (1 if numeric_sum > 0 else 0)
            numeric_col_scores.append((col_idx, score, numeric_count))
    
    # 점수 순으로 정렬
    numeric_col_scores.sort(key=lambda x: x[1], reverse=True)
    numeric_cols = [col for col, _, _ in numeric_col_scores]
    
    print(f"DEBUG: {index_name} - 숫자 열 수: {len(numeric_cols)} (상위 5개: {numeric_cols[:5]})")
    
    if len(numeric_cols) < 1:
        print(f"DEBUG: {index_name} - 숫자 열을 찾을 수 없습니다.")
        return None
    
    # 최신 분기와 전년동분기 열 찾기
    # 헤더 행에서 날짜/분기 정보로 열 찾기
    latest_col = None
    prev_year_col = None
    
    # 헤더 행에서 분기 정보를 포함한 열 찾기
    for col_idx in numeric_cols:
        if col_idx >= len(df.columns):
            continue
        header_val = clean_text(df.iloc[header_row_idx, col_idx])
        
        # 최신 분기 찾기 (2025 2/4, 2025년 2분기, 2025 3/4 등)
        if '2025' in header_val:
            # 3/4분기 또는 4/4분기 우선
            if ('3/4' in header_val or '4/4' in header_val or '3분기' in header_val or '4분기' in header_val or 'Q3' in header_val or 'Q4' in header_val):
                if latest_col is None:
                    latest_col = col_idx
                    print(f"DEBUG: {index_name} - 최신 분기 열 발견(3/4 또는 4/4): {col_idx}, 헤더: {header_val}")
            # 그 다음 2/4분기
            elif ('2/4' in header_val or '2분기' in header_val or 'Q2' in header_val):
                if latest_col is None:
                    latest_col = col_idx
                    print(f"DEBUG: {index_name} - 최신 분기 열 발견(2/4): {col_idx}, 헤더: {header_val}")
        
        # 전년동분기 찾기 (2024 2/4, 2024년 2분기, 2024 3/4 등 - 최신 분기와 같은 분기)
        if '2024' in header_val:
            # 최신 분기가 3/4 또는 4/4이면 전년동분기도 3/4 또는 4/4
            if latest_col is not None:
                latest_header_val = clean_text(df.iloc[header_row_idx, latest_col]) if latest_col < len(df.columns) else ""
                if ('3/4' in latest_header_val or '4/4' in latest_header_val or '3분기' in latest_header_val or '4분기' in latest_header_val):
                    if ('3/4' in header_val or '4/4' in header_val or '3분기' in header_val or '4분기' in header_val or 'Q3' in header_val or 'Q4' in header_val):
                        if prev_year_col is None:
                            prev_year_col = col_idx
                            print(f"DEBUG: {index_name} - 전년동분기 열 발견(3/4 또는 4/4): {col_idx}, 헤더: {header_val}")
            # 최신 분기가 2/4이면 전년동분기도 2/4
            if prev_year_col is None and ('2/4' in header_val or '2분기' in header_val or 'Q2' in header_val):
                prev_year_col = col_idx
                print(f"DEBUG: {index_name} - 전년동분기 열 발견(2/4): {col_idx}, 헤더: {header_val}")
    
    # 헤더에서 찾지 못한 경우, 숫자 열의 위치로 추정
    if latest_col is None:
        latest_col = numeric_cols[-1] if numeric_cols else None
        print(f"DEBUG: {index_name} - 헤더에서 최신 분기를 찾지 못해 마지막 열 사용: {latest_col}")
    
    if prev_year_col is None:
        # 4개 분기 전 찾기
        if len(numeric_cols) >= 5:
            prev_year_col = numeric_cols[-5]  # 4개 분기 전
        elif len(numeric_cols) >= 2:
            # 년도가 다른 열 찾기 시도
            latest_header = clean_text(df.iloc[header_row_idx, latest_col]) if latest_col is not None else ""
            latest_year = None
            if '2025' in latest_header:
                latest_year = '2025'
            elif '2024' in latest_header:
                latest_year = '2024'
            
            # 전년도 열 찾기
            if latest_year:
                for col_idx in numeric_cols:
                    if col_idx == latest_col:
                        continue
                    header_val = clean_text(df.iloc[header_row_idx, col_idx])
                    if latest_year == '2025' and '2024' in header_val:
                        prev_year_col = col_idx
                        break
                    elif latest_year == '2024' and '2023' in header_val:
                        prev_year_col = col_idx
                        break
            
            # 찾지 못한 경우 첫 번째 열 사용
            if prev_year_col is None:
                prev_year_col = numeric_cols[0]
        else:
            prev_year_col = None
        
        print(f"DEBUG: {index_name} - 전년동분기 열: {prev_year_col}")
    
    if latest_col is None or prev_year_col is None:
        print(f"DEBUG: {index_name} - 최신/전년 열을 찾을 수 없습니다.")
        return None
    
    print(f"DEBUG: {index_name} - 최신 열: {latest_col}, 전년 열: {prev_year_col}")
    
    # 분류 열이 있는지 확인 (예: "순유입인구 수", "유입인구 수" 등)
    classification_col_idx = None
    if region_col_idx + 1 < len(df.columns):
        # 지역 열 옆에 분류 열이 있을 수 있음
        sample_values = [clean_text(df.iloc[i, region_col_idx + 1]) for i in range(min(10, len(df)))]
        if any('분류' in val or '순' in val or '유입' in val or '유출' in val for val in sample_values):
            classification_col_idx = region_col_idx + 1
            print(f"DEBUG: {index_name} - 분류 열 발견: {classification_col_idx}")
    
    # 지역별 데이터 추출
    regional_data = {}
    
    for row_idx in range(header_row_idx + 1, len(df)):
        if region_col_idx >= len(df.columns):
            break
        
        region_name_raw = clean_text(df.iloc[row_idx, region_col_idx])
        if not region_name_raw or region_name_raw in ['-', '합계', '소계', '', 'nan', '코드']:
            continue
        
        # 분류가 있는 경우, 특정 분류만 선택 (예: 첫 번째 분류 또는 전체)
        if classification_col_idx is not None:
            classification = clean_text(df.iloc[row_idx, classification_col_idx])
            # 모든 분류를 포함하거나, 특정 분류만 선택
            # 일단 모든 행을 포함하고, 같은 지역의 첫 번째 행만 사용하도록 처리
        
        # 전국 데이터
        if '전국' in region_name_raw:
            latest_val = parse_numeric(df.iloc[row_idx, latest_col])
            prev_val = parse_numeric(df.iloc[row_idx, prev_year_col])
            
            if latest_val is not None and prev_val is not None:
                if prev_val != 0:
                    change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                    regional_data['전국'] = change_rate
                    print(f"DEBUG: {index_name} - 전국: {change_rate:.1f}% (최신: {latest_val}, 전년: {prev_val})")
                else:
                    print(f"DEBUG: {index_name} - 전국: 전년값이 0이어서 계산 불가 (최신: {latest_val}, 전년: {prev_val})")
            continue
        
        # 시도명 매칭 - 더 정확한 매칭
        matched_region = None
        best_match_length = 0
        
        for region in region_names:
            # 정확한 일치 우선
            if region == region_name_raw:
                matched_region = region
                best_match_length = len(region)
                break
            # 부분 일치 (더 긴 매칭이 우선)
            elif region in region_name_raw:
                if len(region) > best_match_length:
                    matched_region = region
                    best_match_length = len(region)
            elif region_name_raw in region:
                if len(region_name_raw) > best_match_length:
                    matched_region = region
                    best_match_length = len(region_name_raw)
        
        # 매칭된 지역이 있고, 아직 데이터가 없거나 같은 지역의 첫 번째 행인 경우
        if matched_region:
            # 분류가 있는 경우, 첫 번째 분류만 사용 (같은 지역의 다른 분류 무시)
            if matched_region not in regional_data:
                latest_val = parse_numeric(df.iloc[row_idx, latest_col])
                prev_val = parse_numeric(df.iloc[row_idx, prev_year_col])
                
                if latest_val is not None and prev_val is not None:
                    if prev_val != 0:
                        change_rate = ((latest_val - prev_val) / abs(prev_val)) * 100
                        regional_data[matched_region] = change_rate
                        print(f"DEBUG: {index_name} - {matched_region}: {change_rate:.1f}% (최신: {latest_val}, 전년: {prev_val})")
                    else:
                        print(f"DEBUG: {index_name} - {matched_region}: 전년값이 0이어서 계산 불가 (최신: {latest_val}, 전년: {prev_val})")
                elif latest_val is not None:
                    # 전년값이 없지만 최신값이 있는 경우, 0으로 처리하거나 스킵
                    print(f"DEBUG: {index_name} - {matched_region}: 전년값 없음, 스킵 (최신: {latest_val})")
                else:
                    print(f"DEBUG: {index_name} - {matched_region}: 값 없음")
    
    print(f"DEBUG: {index_name} - 추출된 지역 수: {len(regional_data)}")
    print(f"DEBUG: {index_name} - 추출된 지역 목록: {list(regional_data.keys())}")
    
    # 최소 5개 지역이 있어야 유효한 것으로 판단 (기준 완화)
    if len(regional_data) >= 5:
        return regional_data
    elif len(regional_data) >= 3:
        # 3개 이상이면 일단 반환하되 경고
        print(f"DEBUG: {index_name} - 경고: 지역 수가 적습니다 ({len(regional_data)}개)")
        return regional_data
    else:
        print(f"DEBUG: {index_name} - 오류: 충분한 지역 데이터가 없습니다 ({len(regional_data)}개)")
        return None


def generate_regional_summary_text(index_name: str, regional_data: Dict[str, float]) -> str:
    """
    지역별 데이터로부터 요약 텍스트를 생성합니다.
    예: "광공업생산은 충북(19.1%), 경기(15.9%) 등 10개 시도에서 전년동분기대비 증가,
         서울(-8.6%), 전남(-5.4%) 등 7개 시도는 감소[전국: 5.8%]"
    """
    region_names = [
        '서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
        '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'
    ]
    
    # 증가/감소 지역 분리
    increasing = []
    decreasing = []
    
    for region in region_names:
        if region in regional_data:
            value = regional_data[region]
            if value > 0:
                increasing.append((region, value))
            elif value < 0:
                decreasing.append((region, value))
    
    # 변화율 순으로 정렬
    increasing.sort(key=lambda x: x[1], reverse=True)
    decreasing.sort(key=lambda x: x[1])
    
    # 전국 평균
    national_avg = regional_data.get('전국', 0)
    
    # 텍스트 생성
    parts = []
    
    # 증가 지역
    if increasing:
        top_regions = increasing[:2]  # 상위 2개
        region_list = ', '.join([f"{r}({v:.1f}%)" for r, v in top_regions])
        parts.append(f"{region_list} 등 {len(increasing)}개 시도에서 전년동분기대비 증가")
    
    # 감소 지역
    if decreasing:
        top_regions = decreasing[:2]  # 하위 2개
        region_list = ', '.join([f"{r}({v:.1f}%)" for r, v in top_regions])
        parts.append(f"{region_list} 등 {len(decreasing)}개 시도는 감소")
    
    # 지표명에 따른 텍스트
    if index_name == '고용률':
        text = f"• 고용(고용률)은 {', '.join(parts)}[전국: {national_avg:.1f}%p]"
    elif index_name == '소비자물가':
        if increasing:
            top_regions = increasing[:2]
            region_list = ', '.join([f"{r}({v:.1f}%)" for r, v in top_regions])
            text = f"• 물가(소비자물가)는 {region_list} 등 모든 시도에서 전년동분기대비 상승[전국: {national_avg:.1f}%]"
        else:
            text = f"• 물가(소비자물가)는 모든 시도에서 전년동분기대비 상승[전국: {national_avg:.1f}%]"
    elif index_name == '소매판매':
        text = f"• 소비(소매판매)는 {', '.join(parts)}[전국: {national_avg:.1f}%]"
    elif index_name == '수출':
        text = f"• 수출(통관기준)은 {', '.join(parts)}[전국: {national_avg:.1f}%]"
    elif index_name == '서비스업생산':
        text = f"◦ 서비스업생산은 {', '.join(parts)}[전국: {national_avg:.1f}%]"
    else:
        text = f"• {index_name}은 {', '.join(parts)}[전국: {national_avg:.1f}%]"
    
    return text


@app.post("/api/analyze-excel-structure")
async def analyze_excel_structure(file: UploadFile = File(...)):
    """
    엑셀 파일의 구조를 분석하여 어떤 데이터를 추출할 수 있는지 미리 보여줍니다.
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일명이 없습니다.")
        
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            raise HTTPException(status_code=400, detail="엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.")
        
        # 파일 읽기
        contents = await file.read()
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="업로드된 파일이 비어있습니다.")
        
        # 엑셀 파일 파싱
        try:
            if file.filename.endswith('.xls'):
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='xlrd')
            else:
                excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
            
            sheet_names = excel_file.sheet_names
            
            # 지표명 매핑: INDICATOR_CONFIG 사용 (중앙 관리)
            
            # 각 시트 분석
            analysis_result = {
                'filename': file.filename,
                'total_sheets': len(sheet_names),
                'all_sheets': sheet_names,
                'matched_indicators': [],
                'unmatched_sheets': []
            }
            
            # 매칭된 지표 찾기
            matched_sheets = set()
            for indicator_name, config in INDICATOR_CONFIG.items():
                keywords = config['sheet_keywords']
                for sheet_name in sheet_names:
                    sheet_lower = sheet_name.lower()
                    for keyword in keywords:
                        if keyword.lower() in sheet_lower or sheet_lower in keyword.lower():
                            matched_sheets.add(sheet_name)
                            analysis_result['matched_indicators'].append({
                                'indicator': indicator_name,
                                'sheet_name': sheet_name,
                                'keywords': keywords
                            })
                            break
                    if sheet_name in matched_sheets:
                        break
            
            # 매칭되지 않은 시트
            analysis_result['unmatched_sheets'] = [s for s in sheet_names if s not in matched_sheets]
            
            return {
                "success": True,
                "message": "엑셀 파일 구조 분석 완료",
                "analysis": analysis_result
            }
            
        except Exception as e:
            import traceback
            print(f"DEBUG: 엑셀 파일 분석 오류: {str(e)}")
            print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
            raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


@app.post("/api/extract-regional-summary")
async def extract_regional_summary(file: UploadFile = File(...)):
    """
    엑셀 파일의 각 지표 시트에서 지역경제동향 요약 데이터를 추출합니다.
    
    각 지표별 시트(광공업생산, 서비스업생산, 소매판매, 수출, 고용률, 소비자물가)에서
    지역별 전년동분기대비 변화율을 계산하여 요약 텍스트와 테이블 데이터를 생성합니다.
    
    Returns:
        {
            'success': bool,
            'summary_text': str,  # 요약 텍스트
            'data': {
                'regions': [...],  # 시도별 데이터
                'national': {...}  # 전국 데이터
            }
        }
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일명이 없습니다.")
        
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            raise HTTPException(status_code=400, detail="엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.")
        
        # 파일 읽기
        contents = await file.read()
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="업로드된 파일이 비어있습니다.")
        
        # 엑셀 파일 파싱
        try:
            print(f"DEBUG: 엑셀 파일 읽기 시작 - 파일명: {file.filename}, 크기: {len(contents)} bytes")
            
            # 파일 확장자에 따라 엔진 선택
            if file.filename.endswith('.xls'):
                # .xls 파일은 xlrd 사용 (하지만 xlrd 2.0+는 .xlsx만 지원하므로 openpyxl 시도)
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except:
                    try:
                        excel_file = pd.ExcelFile(io.BytesIO(contents), engine='xlrd')
                    except Exception as e:
                        print(f"DEBUG: xlrd 엔진 실패: {str(e)}")
                        raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다. .xls 파일은 xlrd 라이브러리가 필요합니다: {str(e)}")
            else:
                # .xlsx 파일은 openpyxl 사용
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except Exception as e:
                    print(f"DEBUG: openpyxl 엔진 실패: {str(e)}")
                    raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
            
            sheet_names = excel_file.sheet_names
            print(f"DEBUG: 엑셀 파일 시트 목록: {sheet_names}")
            
            if not sheet_names:
                raise HTTPException(status_code=400, detail="엑셀 파일에 시트가 없습니다.")
            
            # 지표명 매핑: INDICATOR_CONFIG 사용
            print(f"DEBUG: 엑셀 시트 목록: {sheet_names}")
            print(f"DEBUG: 각 시트명 상세 확인:")
            for sheet in sheet_names:
                print(f"  - '{sheet}'")
            
            # 각 지표별 데이터 추출
            all_regional_data = {}
            summary_texts = []
            
            print(f"DEBUG: 찾을 지표: {list(INDICATOR_CONFIG.keys())}")
            
            for indicator_name, config in INDICATOR_CONFIG.items():
                keywords = config['sheet_keywords']
                
                # 해당 지표의 시트 찾기 (부분 일치)
                found_sheet = None
                best_match_score = 0
                
                for sheet_name in sheet_names:
                    # 시트명과 키워드 비교
                    sheet_lower = sheet_name.lower().strip()
                    sheet_normalized = sheet_name.strip()
                    
                    for keyword in keywords:
                        keyword_lower = keyword.lower().strip()
                        keyword_normalized = keyword.strip()
                        
                        # 정확한 일치 (가장 높은 우선순위)
                        if keyword_normalized == sheet_normalized or keyword_lower == sheet_lower:
                            found_sheet = sheet_name
                            best_match_score = 100
                            print(f"DEBUG: {indicator_name} -> 시트 '{sheet_name}' 정확히 매칭됨")
                            break
                        
                        # 부분 일치 (키워드가 시트명에 포함)
                        elif keyword_lower in sheet_lower or sheet_lower in keyword_lower:
                            score = len(keyword_lower) / len(sheet_lower) if sheet_lower else 0
                            if score > best_match_score:
                                found_sheet = sheet_name
                                best_match_score = score
                                print(f"DEBUG: {indicator_name} -> 시트 '{sheet_name}' 부분 매칭 (점수: {score:.2f})")
                    
                    if best_match_score >= 100:
                        break
                
                if not found_sheet:
                    print(f"DEBUG: ❌ {indicator_name} 시트를 찾을 수 없습니다.")
                    print(f"DEBUG: 사용 가능한 시트: {sheet_names}")
                    print(f"DEBUG: 검색 키워드: {keywords}")
                    # 시트를 못 찾았어도 빈 데이터로 표시 (None이면 '-'로 표시됨)
                    all_regional_data[indicator_name] = {}
                    print(f"DEBUG: {indicator_name} - 빈 데이터로 설정됨 (시트 없음)")
                    continue
                
                print(f"DEBUG: ✅ {indicator_name} -> 시트 '{found_sheet}' 선택됨")
                
                try:
                    # 파일 포인터를 다시 처음으로 (여러 번 읽기 위해)
                    file_buffer = io.BytesIO(contents)
                    
                    # 엔진 자동 선택
                    engine = 'openpyxl'
                    if file.filename.endswith('.xls'):
                        try:
                            df = pd.read_excel(file_buffer, sheet_name=found_sheet, header=None, engine='xlrd')
                        except:
                            file_buffer.seek(0)  # 포인터 리셋
                            df = pd.read_excel(file_buffer, sheet_name=found_sheet, header=None, engine='openpyxl')
                            engine = 'openpyxl'
                    else:
                        df = pd.read_excel(file_buffer, sheet_name=found_sheet, header=None, engine='openpyxl')
                    
                    df = df.dropna(how='all').dropna(axis=1, how='all')
                    
                    if df.empty:
                        print(f"DEBUG: {indicator_name} 시트({found_sheet})가 비어있습니다.")
                        continue
                    
                    print(f"DEBUG: {indicator_name} 시트({found_sheet}) 분석 시작 - 크기: {df.shape}")
                    # 개선된 추출 함수 사용
                    regional_data = extract_regional_data_improved(df, found_sheet, indicator_name, debug=True)
                    
                    if regional_data and len(regional_data) >= 3:
                        all_regional_data[indicator_name] = regional_data
                        summary_text = generate_regional_summary_text(indicator_name, regional_data)
                        summary_texts.append(summary_text)
                        print(f"DEBUG: ✅ {indicator_name} 데이터 추출 성공: {len(regional_data)}개 지역")
                    else:
                        print(f"DEBUG: ❌ {indicator_name} 데이터 추출 실패 또는 충분하지 않음: {len(regional_data) if regional_data else 0}개 지역")
                        # 데이터 추출 실패 시 빈 딕셔너리로 표시 (None이면 '-'로 표시됨)
                        all_regional_data[indicator_name] = {}
                        print(f"DEBUG: {indicator_name} - 빈 데이터로 설정됨 (추출 실패)")
                    
                except Exception as e:
                    import traceback
                    print(f"DEBUG: {indicator_name} 시트 처리 중 오류: {str(e)}")
                    print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
                    # 오류 발생 시에도 빈 데이터로 설정
                    all_regional_data[indicator_name] = {}
                    print(f"DEBUG: {indicator_name} - 빈 데이터로 설정됨 (예외 발생)")
                    continue
            
            # 모든 지표가 등록되어 있도록 보장 (없으면 빈 딕셔너리)
            for indicator_name in INDICATOR_CONFIG.keys():
                if indicator_name not in all_regional_data:
                    all_regional_data[indicator_name] = {}
            
            # 최소한 하나의 지표라도 추출되었는지 확인
            successful_indicators = [ind for ind, data in all_regional_data.items() if data and len(data) >= 3]
            failed_indicators = [ind for ind in INDICATOR_CONFIG.keys() if not all_regional_data.get(ind) or len(all_regional_data.get(ind, {})) < 3]
            
            print(f"\nDEBUG: 데이터 추출 요약:")
            print(f"  성공한 지표: {successful_indicators}")
            print(f"  실패한 지표: {failed_indicators}")
            print(f"  전체 지표 데이터: {list(all_regional_data.keys())}")
            
            # 성공한 지표가 없어도 계속 진행 (실패한 지표는 '-'로 표시됨)
            if not successful_indicators:
                print(f"WARNING: 모든 지표의 데이터 추출이 실패했습니다. 빈 테이블을 반환합니다.")
            
            # 테이블 데이터 구성
            table_regions = []
            table_national = {}
            
            # 각 지역별로 데이터 구성 (중앙 설정 사용)
            for region in REGION_NAMES:
                region_data = {
                    'name': region,
                    'manufacturing': all_regional_data.get('광공업생산', {}).get(region, None),
                    'service': all_regional_data.get('서비스업생산', {}).get(region, None),
                    'retail': all_regional_data.get('소매판매', {}).get(region, None),
                    'export': all_regional_data.get('수출', {}).get(region, None),
                    'employment': all_regional_data.get('고용률', {}).get(region, None),
                    'price': all_regional_data.get('소비자물가', {}).get(region, None)
                }
                table_regions.append(region_data)
            
            # 전국 데이터
            table_national = {
                'manufacturing': all_regional_data.get('광공업생산', {}).get('전국', None),
                'service': all_regional_data.get('서비스업생산', {}).get('전국', None),
                'retail': all_regional_data.get('소매판매', {}).get('전국', None),
                'export': all_regional_data.get('수출', {}).get('전국', None),
                'employment': all_regional_data.get('고용률', {}).get('전국', None),
                'price': all_regional_data.get('소비자물가', {}).get('전국', None)
            }
            
            # 디버깅: 최종 데이터 확인
            print(f"\nDEBUG: 최종 테이블 데이터 구성 완료")
            print(f"  지역 수: {len(table_regions)}")
            for region_data in table_regions[:3]:  # 처음 3개만 출력
                print(f"  {region_data['name']}: 광공={region_data['manufacturing']}, 수출={region_data['export']}, 고용={region_data['employment']}")
            print(f"  전국: 광공={table_national.get('manufacturing')}, 수출={table_national.get('export')}, 고용={table_national.get('employment')}\n")
            
            # 요약 텍스트 결합
            summary_text = '\n'.join(summary_texts)
            
            # 분기 정보 추출 (첫 번째 성공한 지표에서 추출)
            quarter_info = None
            if successful_indicators:
                # 첫 번째 성공한 지표의 시트에서 분기 정보 추출
                first_indicator = successful_indicators[0]
                found_sheet_for_quarter = None
                for sheet_name in sheet_names:
                    keywords = INDICATOR_CONFIG[first_indicator]['sheet_keywords']
                    for keyword in keywords:
                        if keyword.lower() in sheet_name.lower() or sheet_name.lower() in keyword.lower():
                            found_sheet_for_quarter = sheet_name
                            break
                    if found_sheet_for_quarter:
                        break
                
                if found_sheet_for_quarter:
                    try:
                        file_buffer = io.BytesIO(contents)
                        df = pd.read_excel(file_buffer, sheet_name=found_sheet_for_quarter, header=None, engine='openpyxl')
                        df = df.dropna(how='all').dropna(axis=1, how='all')
                        
                        # 헤더 행 찾기
                        from regional_data_extractor import find_header_row
                        header_row_idx = find_header_row(df, first_indicator, debug=False)
                        
                        # 분기 정보 추출
                        from regional_data_extractor import find_time_columns
                        latest_col, _ = find_time_columns(df, header_row_idx, first_indicator)
                        
                        if latest_col is not None:
                            from regional_data_extractor import clean_text
                            header_val = clean_text(df.iloc[header_row_idx, latest_col])
                            
                            # 년도와 분기 추출
                            year = None
                            quarter = None
                            for y in ['2025', '2024', '2023', '2022']:
                                if y in header_val:
                                    year = y
                                    break
                            
                            if '4/4' in header_val or '4분기' in header_val:
                                quarter = 4
                            elif '3/4' in header_val or '3분기' in header_val:
                                quarter = 3
                            elif '2/4' in header_val or '2분기' in header_val:
                                quarter = 2
                            elif '1/4' in header_val or '1분기' in header_val:
                                quarter = 1
                            
                            if year and quarter:
                                quarter_info = f"{year}년 {quarter}/{4 if quarter == 4 else quarter}분기"
                    except Exception as e:
                        print(f"DEBUG: 분기 정보 추출 실패: {str(e)}")
            
            return {
                "success": True,
                "message": "지역경제동향 요약 데이터 추출 완료",
                "summary_text": summary_text,
                "quarter": quarter_info or "2025년 2/4분기",  # 기본값 설정
                "data": {
                    "regions": table_regions,
                    "national": table_national
                }
            }
            
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


def format_number(value: Optional[float], is_percentage_point: bool = False) -> str:
    """숫자를 마크다운 형식으로 포맷팅합니다."""
    if value is None:
        return "-"
    
    if is_percentage_point:
        # 고용률은 %p 단위
        return f"{value:.1f}%p" if value >= 0 else f"{value:.1f}%p"
    else:
        # 일반 퍼센트는 % 단위
        return f"{value:.1f}%" if value >= 0 else f"{value:.1f}%"


def format_number_simple(value: Optional[float]) -> str:
    """숫자를 간단한 형식으로 포맷팅합니다 (부호 포함)."""
    if value is None:
        return "-"
    return f"{value:.1f}" if value >= 0 else f"{value:.1f}"

def format_number_for_table(value: Optional[float], is_percentage_point: bool = False) -> str:
    """표 형식에서 사용할 숫자 포맷팅 (고용률은 %p, 나머지는 일반 숫자)."""
    if value is None:
        return "-"
    if is_percentage_point:
        return f"{value:.1f}"  # 표에서는 %p 표시 없이 숫자만
    return f"{value:.1f}" if value >= 0 else f"{value:.1f}"


def generate_markdown_from_excel(
    all_regional_data: Dict[str, Dict[str, float]],
    template_path: str = "2025년_3분기_지역경제동향_보도자료_parsed_cleaned.md"
) -> str:
    """
    엑셀 데이터를 기반으로 마크다운 파일을 생성합니다.
    
    Args:
        all_regional_data: 지표별 지역별 데이터
            {
                '광공업생산': {'서울': -8.6, '부산': -2.1, ..., '전국': 5.8},
                '서비스업생산': {...},
                ...
            }
        template_path: 템플릿 파일 경로
    
    Returns:
        생성된 마크다운 내용
    """
    import os
    
    # 템플릿 파일 읽기
    if not os.path.exists(template_path):
        # 상대 경로로 시도
        template_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), template_path)
    
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"템플릿 파일을 찾을 수 없습니다: {template_path}")
    
    with open(template_path, 'r', encoding='utf-8') as f:
        template_content = f.read()
    
    # 지역명 매핑 (표 형식에서 사용)
    region_order = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종',
                    '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주']
    
    # 지표 매핑
    indicator_map = {
        '광공업생산': 'manufacturing',
        '서비스업생산': 'service',
        '소매판매': 'retail',
        '수출': 'export',
        '고용률': 'employment',
        '소비자물가': 'price'
    }
    
    # 1. 요약 섹션의 숫자 교체
    # 각 지표별로 요약 텍스트 생성 및 교체
    for indicator_name, indicator_key in indicator_map.items():
        data = all_regional_data.get(indicator_name, {})
        if not data:
            continue
        
        # 증가 지역과 감소 지역 분리
        increase_regions = []
        decrease_regions = []
        
        for region in region_order:
            value = data.get(region)
            if value is not None:
                if value > 0:
                    increase_regions.append((region, value))
                elif value < 0:
                    decrease_regions.append((region, abs(value)))
        
        # 상위 2개 지역 선택
        increase_regions.sort(key=lambda x: x[1], reverse=True)
        decrease_regions.sort(key=lambda x: x[1], reverse=True)
        
        # 전국 데이터
        national_value = data.get('전국')
        
        # 요약 텍스트 패턴 찾기 및 교체
        # 고용률은 "상승/하락"과 "%p" 사용, 나머지는 "증가/감소"와 "%" 사용
        is_employment = (indicator_name == '고용률')
        unit = "%p" if is_employment else "%"
        direction_up = "상승" if is_employment else "증가"
        direction_down = "하락" if is_employment else "감소"
        
        # 요약 섹션에서 해당 지표의 전체 라인 찾기
        # 예: "• 광공업생산은 충북(19.1%), 경기(15.9%) 등 10개 시도에서 전년동분기대비 증가, 서울(-8.6%), 전남(-5.4%) 등 7개 시도는 감소[전국: 5.8%]"
        summary_line_pattern = rf"([•◦])\s*({indicator_name}[은는])([^•]*?)(\[전국:[^\]]+\])"
        
        def replace_summary_line(match):
            bullet = match.group(1)
            prefix = match.group(2)
            middle = match.group(3)
            
            # 증가 지역 텍스트 생성
            increase_text = ""
            if increase_regions:
                top2 = increase_regions[:2]
                increase_text = f"{top2[0][0]}({format_number_simple(top2[0][1])}{unit})"
                if len(top2) > 1:
                    increase_text += f", {top2[1][0]}({format_number_simple(top2[1][1])}{unit})"
                increase_count = len([r for r in region_order if data.get(r, 0) > 0])
                increase_text += f" 등 {increase_count}개 시도에서 전년동분기대비 {direction_up}"
            
            # 감소 지역 텍스트 생성
            decrease_text = ""
            if decrease_regions:
                top2 = decrease_regions[:2]
                decrease_text = f", {top2[0][0]}(-{format_number_simple(top2[0][1])}{unit})"
                if len(top2) > 1:
                    decrease_text += f", {top2[1][0]}(-{format_number_simple(top2[1][1])}{unit})"
                decrease_count = len([r for r in region_order if data.get(r, 0) < 0])
                decrease_text += f" 등 {decrease_count}개 시도는 {direction_down}"
            
            # 전국 데이터
            national_text = ""
            if national_value is not None:
                national_text = f"[전국: {format_number_simple(national_value)}{unit}]"
            
            new_text = f"{bullet} {prefix}{increase_text}{decrease_text}{national_text}"
            return new_text
        
        # 요약 섹션에서 해당 지표 텍스트 교체
        template_content = re.sub(summary_line_pattern, replace_summary_line, template_content)
        
        # 전국 데이터만 별도로 교체 (위에서 교체되지 않은 경우)
        if national_value is not None:
            pattern_national = rf"\[전국:\s*([-\d.]+)%?p?\]"
            # 해당 지표 섹션에서만 교체
            indicator_section_pattern = rf"({indicator_name}[은는][^\[]*?)\[전국:\s*[-\d.]+%?p?\]"
            def replace_national_only(match):
                return match.group(1) + f"[전국: {format_number_simple(national_value)}{unit}]"
            template_content = re.sub(indicator_section_pattern, replace_national_only, template_content)
    
    # 2. 표 형식의 숫자 교체
    # 예: "서 울 -8.6 6.1 -2.7 -2.8 0.5 1.9"
    # 지역명 매핑 (표 형식의 공백 포함 지역명 -> 실제 지역명)
    region_name_mapping = {
        '서 울': '서울',
        '부 산': '부산',
        '대 구': '대구',
        '인 천': '인천',
        '광 주': '광주',
        '대 전': '대전',
        '울 산': '울산',
        '세 종': '세종',
        '경 기': '경기',
        '강 원': '강원',
        '충 북': '충북',
        '충 남': '충남',
        '전 북': '전북',
        '전 남': '전남',
        '경 북': '경북',
        '경 남': '경남',
        '제 주': '제주',
        '전 국': '전국'
    }
    
    # 표 섹션 찾기
    table_start_pattern = r"<[^>]*주요 지역경제 지표[^>]*>"
    table_end_pattern = r"- \d+ -"
    
    # 표 섹션 추출
    table_match = re.search(table_start_pattern + r".*?" + table_end_pattern, template_content, re.DOTALL)
    if table_match:
        table_section = table_match.group(0)
        table_lines = table_section.split('\n')
        
        # 각 행 교체
        new_table_lines = []
        for line in table_lines:
            # 지역명 행인지 확인
            for region_display, region_key in region_name_mapping.items():
                if line.strip().startswith(region_display):
                    # 숫자 부분 교체
                    values = []
                    for indicator_name in ['광공업생산', '서비스업생산', '소매판매', '수출', '고용률', '소비자물가']:
                        data = all_regional_data.get(indicator_name, {})
                        value = data.get(region_key)
                        is_pp = (indicator_name == '고용률')
                        if value is not None:
                            values.append(format_number_for_table(value, is_pp))
                        else:
                            values.append("-")
                    
                    # 원본 형식 유지 (공백 포함)
                    new_line = f"{region_display} {' '.join(values)}"
                    new_table_lines.append(new_line)
                    break
            else:
                # 지역명 행이 아니면 그대로 유지
                new_table_lines.append(line)
        
        # 교체된 표 섹션으로 대체
        new_table_section = '\n'.join(new_table_lines)
        template_content = template_content.replace(table_section, new_table_section)
    
    # 3. 각 부문별 상세 설명의 숫자 교체
    # 예: "전년동분기대비 5.8% 증가"
    for indicator_name, indicator_key in indicator_map.items():
        data = all_regional_data.get(indicator_name, {})
        national_value = data.get('전국')
        
        if national_value is not None:
            # "전년동분기대비 X.X% 증가/감소" 패턴 교체
            pattern_detail = rf"전년동분기대비\s+([-\d.]+)%\s+(증가|감소)"
            def replace_detail(match):
                direction = "증가" if national_value > 0 else "감소"
                return f"전년동분기대비 {format_number_simple(abs(national_value))}% {direction}"
            
            # 해당 지표 섹션에서만 교체
            if indicator_name == '광공업생산':
                section_pattern = r"(생산\s*•\s*\(광공업생산\)[^•]*?전년동분기대비\s+)[-\d.]+(%\s+증가)"
                template_content = re.sub(
                    section_pattern,
                    lambda m: f"{m.group(1)}{format_number_simple(abs(national_value))}% 증가",
                    template_content
                )
            elif indicator_name == '서비스업생산':
                section_pattern = r"(•\s*\(서비스업생산\)[^•]*?전년동분기대비\s+)[-\d.]+(%\s+증가)"
                template_content = re.sub(
                    section_pattern,
                    lambda m: f"{m.group(1)}{format_number_simple(abs(national_value))}% 증가",
                    template_content
                )
            elif indicator_name == '소매판매':
                section_pattern = r"(소비\s*•\s*\(소매판매\)[^•]*?전년동분기대비\s+)[-\d.]+(%\s+증가)"
                template_content = re.sub(
                    section_pattern,
                    lambda m: f"{m.group(1)}{format_number_simple(abs(national_value))}% 증가",
                    template_content
                )
    
    # 4. 그래프 데이터 교체 (간단한 형식)
    # 예: "전국 5.8" -> 실제 데이터로 교체
    for indicator_name in ['광공업생산', '서비스업생산', '소매판매', '수출', '고용률', '소비자물가']:
        data = all_regional_data.get(indicator_name, {})
        
        # 그래프 섹션 찾기
        graph_section_pattern = rf"<[^>]*{indicator_name}[^>]*>.*?전국\s+([-\d.]+)"
        def replace_graph_national(match):
            national_value = data.get('전국')
            if national_value is not None:
                return match.group(0).replace(match.group(1), format_number_simple(national_value))
            return match.group(0)
        
        template_content = re.sub(graph_section_pattern, replace_graph_national, template_content, flags=re.DOTALL)
        
        # 지역별 그래프 데이터 교체
        for region in region_order:
            value = data.get(region)
            if value is not None:
                pattern_region_graph = rf"{region}\s+([-\d.]+)"
                template_content = re.sub(
                    pattern_region_graph,
                    lambda m: f"{region} {format_number_simple(value)}" if m.group(0).startswith(region) else m.group(0),
                    template_content,
                    count=1
                )
    
    return template_content


@app.post("/api/generate-markdown")
async def generate_markdown(file: UploadFile = File(...)):
    """
    엑셀 파일을 업로드하여 마크다운 파일을 생성합니다.
    
    엑셀 파일에서 지역경제동향 데이터를 추출하고,
    템플릿 파일의 숫자를 실제 데이터로 교체하여 마크다운 파일을 생성합니다.
    
    Returns:
        {
            'success': bool,
            'markdown': str,  # 생성된 마크다운 내용
            'filename': str   # 다운로드할 파일명
        }
    """
    try:
        if not file.filename:
            raise HTTPException(status_code=400, detail="파일명이 없습니다.")
        
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            raise HTTPException(status_code=400, detail="엑셀 파일(.xlsx, .xls)만 업로드할 수 있습니다.")
        
        # 파일 읽기
        contents = await file.read()
        if len(contents) == 0:
            raise HTTPException(status_code=400, detail="업로드된 파일이 비어있습니다.")
        
        # 엑셀 파일 파싱 및 데이터 추출 (기존 로직 재사용)
        try:
            print(f"DEBUG: 마크다운 생성 - 엑셀 파일 읽기 시작")
            
            if file.filename.endswith('.xls'):
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except:
                    try:
                        excel_file = pd.ExcelFile(io.BytesIO(contents), engine='xlrd')
                    except Exception as e:
                        raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
            else:
                try:
                    excel_file = pd.ExcelFile(io.BytesIO(contents), engine='openpyxl')
                except Exception as e:
                    raise HTTPException(status_code=400, detail=f"엑셀 파일을 읽을 수 없습니다: {str(e)}")
            
            sheet_names = excel_file.sheet_names
            print(f"DEBUG: 시트 목록: {sheet_names}")
            
            # 모든 지표 데이터 추출
            all_regional_data = {}
            
            for indicator_name, config in INDICATOR_CONFIG.items():
                found_sheet = None
                for sheet_name in sheet_names:
                    keywords = config['sheet_keywords']
                    for keyword in keywords:
                        if keyword.lower() in sheet_name.lower() or sheet_name.lower() in keyword.lower():
                            found_sheet = sheet_name
                            break
                    if found_sheet:
                        break
                
                if found_sheet:
                    try:
                        df = pd.read_excel(io.BytesIO(contents), sheet_name=found_sheet, header=None, engine='openpyxl')
                        df = df.dropna(how='all').dropna(axis=1, how='all')
                        
                        if df.empty:
                            print(f"DEBUG: {indicator_name} 시트({found_sheet})가 비어있습니다.")
                            continue
                        
                        print(f"DEBUG: {indicator_name} 시트({found_sheet}) 분석 시작")
                        regional_data = extract_regional_data_improved(df, found_sheet, indicator_name, debug=False)
                        
                        if regional_data and len(regional_data) >= 3:
                            all_regional_data[indicator_name] = regional_data
                            print(f"DEBUG: ✅ {indicator_name} 데이터 추출 성공: {len(regional_data)}개 지역")
                        else:
                            print(f"DEBUG: ❌ {indicator_name} 데이터 추출 실패")
                            all_regional_data[indicator_name] = {}
                    except Exception as e:
                        import traceback
                        print(f"DEBUG: {indicator_name} 시트 처리 중 오류: {str(e)}")
                        all_regional_data[indicator_name] = {}
                        continue
                else:
                    print(f"DEBUG: {indicator_name} 시트를 찾을 수 없습니다.")
                    all_regional_data[indicator_name] = {}
            
            # 최소한 하나의 지표라도 추출되었는지 확인
            successful_indicators = [ind for ind, data in all_regional_data.items() if data and len(data) >= 3]
            
            if not successful_indicators:
                raise HTTPException(status_code=400, detail="엑셀 파일에서 데이터를 추출할 수 없습니다. 시트명과 데이터 형식을 확인해주세요.")
            
            # 마크다운 생성
            try:
                markdown_content = generate_markdown_from_excel(all_regional_data)
                
                # 파일명 생성 (원본 파일명 기반)
                base_name = os.path.splitext(file.filename)[0]
                output_filename = f"{base_name}_보도자료_생성.md"
                
                return {
                    "success": True,
                    "markdown": markdown_content,
                    "filename": output_filename
                }
            except FileNotFoundError as e:
                raise HTTPException(status_code=500, detail=f"템플릿 파일을 찾을 수 없습니다: {str(e)}")
            except Exception as e:
                import traceback
                print(f"DEBUG: 마크다운 생성 중 오류: {str(e)}")
                print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
                raise HTTPException(status_code=500, detail=f"마크다운 생성 중 오류가 발생했습니다: {str(e)}")
            
        except HTTPException:
            raise
        except Exception as e:
            import traceback
            print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
            print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
            raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")
    
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"DEBUG: 예상치 못한 오류 발생: {str(e)}")
        print(f"DEBUG: 트레이스백:\n{traceback.format_exc()}")
        raise HTTPException(status_code=500, detail=f"서버 오류: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

