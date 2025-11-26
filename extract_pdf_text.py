import pdfplumber
import sys

def extract_text_from_pdf(pdf_path):
    """PDF 파일에서 텍스트를 추출합니다."""
    text_content = []
    
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    text_content.append(text)
        
        return "\n".join(text_content)
    except Exception as e:
        print(f"오류 발생: {e}", file=sys.stderr)
        return None

if __name__ == "__main__":
    pdf_path = "2025년+3분기+지역경제동향+보도자료-ocr.pdf"
    text = extract_text_from_pdf(pdf_path)
    
    if text:
        print(text)
    else:
        sys.exit(1)


