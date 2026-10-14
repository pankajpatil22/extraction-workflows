import io
import pymupdf
from docx import Document
from openpyxl import Workbook
from app.documents import extract
import pytest

def test_pdf_provenance_and_ocr():
    with pymupdf.open() as d:
        d.new_page().insert_text((72,72), 'Construction Year: 1987')
        d.new_page()
        result = extract(d.tobytes(), 'pdf')
    assert result['page_count'] == 2
    assert result['status'] == 'requires_ocr'
    assert result['pages'][0]['page'] == 1
    assert result['pages'][0]['blocks'][0]['bbox']
    assert result['pages'][1]['status'] == 'requires_ocr'

def test_word_structure():
    d = Document()
    d.add_heading('Site', 1)
    d.add_paragraph('Warehouse')
    d.add_table(1,1).cell(0,0).text = '1987'
    b = io.BytesIO(); d.save(b)
    x = extract(b.getvalue(), 'docx')
    assert x['pages'][0]['style'] == 'Heading 1'
    assert x['pages'][-1]['table'] == 0
    assert x['pages'][-1]['rows'] == [['1987']]
    assert all(p['page'] is None for p in x['pages'])

def test_excel_formulas_provenance_and_tables():
    from openpyxl.worksheet.table import Table
    w = Workbook(); s = w.active; s.title = 'Permits'
    s.append(['Year', 'Total']); s.append([1987, '=A2+1'])
    s.add_table(Table(displayName='PermitsTable', ref='A1:B2'))
    b=io.BytesIO(); w.save(b)
    x=extract(b.getvalue(), 'xlsx')
    row=x['pages'][1]
    assert row['sheet']=='Permits' and row['row']==2
    assert row['cells'][1] == {'cell':'B2','value':None,'formula':'=A2+1'}
    assert row['tables']==['A1:B2']
