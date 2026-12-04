"""Update the report tables from the computed output and export editable Word."""
import csv
import json
import re
from pathlib import Path
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn

ROOT=Path(__file__).resolve().parent
REPORT=ROOT/'AI_CAPEX_美国经济影响_研究报告.md'
SCENARIO_TABLE='<!-- SCENARIO_TABLE -->'
METRICS=('gdp_gap','gdp_level_pct','gdp_growth_pp','pce_gap','jobs_k')

def rows(path):
    with path.open(encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))

def table():
    scenarios=rows(ROOT/'data/parameters/scenarios.csv')
    labels={r['scenario']:r['中文名'] for r in scenarios}
    annual=rows(ROOT/'data/annual.csv')
    requested=['std_recover','std_persist','std_catchup','rate_recover','rate_persist','mild','mild20',
               'efficiency','efficiency20','delay3','delay6','delay12','returns_flat','returns',
               'returns_deep','finance']
    headings=('情景','政策','GDP金额差','GDP水平差','GDP增速差','消费额差','就业差')
    out=['| '+' | '.join(headings)+' |','|---|---|---:|---:|---:|---:|---:|']
    for sc in requested:
        for policy, label in [('fixed','固定'),('response','响应')]:
            sample=[r for r in annual if r['scenario']==sc and r['policy']==policy and r['year']<='2029']
            values=[]
            for metric in METRICS:
                precision=2 if metric in ('gdp_level_pct','gdp_growth_pp') else 1
                vals=[float(r[metric]) for r in sample]
                values.append(' / '.join(f'{0.0 if abs(v)<.5*10**(-precision) else v:.{precision}f}' for v in vals))
            out.append('| '+' | '.join([labels[sc],label,*values])+' |')
    return '\n'.join(out)

def equipment_report():
    sample=rows(ROOT/'data/equipment_sensitivity.csv')
    fixed=[row for row in sample if row['policy']=='fixed' and row['year']=='2027'
           and row['physical_equipment_unchanged']=='False']
    linked='／'.join(f"{float(row['jobs_k']):.1f}" for row in fixed)
    first='／'.join(f"{float(row['first_round_jobs']):.1f}" for row in fixed)
    summary=('**设备降价后的岗位增量取决于物理投入。** 2027年政策固定且实际设备投入与劳动同比变化时，'
             f'两种降价幅度的首轮岗位增{first}千人，总岗位增{linked}千人。'
             '物理数量及安装工时固定时，首轮岗位均为零，首年总岗位也为零。政策和收入反馈可改变总岗位。')
    headings='| 降速 | 政策 | 投入假设 | 实际投资差 | 价格项 | 名义缺口 | 首轮岗位差 | 反馈岗位差 | 总岗位差 |'
    table=[headings,'|---|---|---|---:|---:|---:|---:|---:|---:|']
    for case in ('efficiency','efficiency20'):
        for policy in ('fixed','response'):
            for held in ('False','True'):
                chosen=[row for row in sample if (row['case'],row['policy'],row['physical_equipment_unchanged'])==(case,policy,held)]
                keys=('investment','price_gap_nominal','target_nominal_investment_gap','first_round_jobs','feedback_jobs_k','jobs_k')
                values=[' / '.join(f"{float(row[key])+0:.2f}" for row in chosen) for key in keys]
                table.append('| '+' | '.join(['10点' if case=='efficiency' else '20点','固定' if policy=='fixed' else '响应',
                    '实际设备投入与劳动同比变化' if held=='False' else '物理数量及安装工时不变',*values])+' |')
    return summary,'\n'.join(table)

def add_inline(p, value):
    # Source links stay visible and copyable in the editable content draft.
    for bit in re.split(r'(\*\*.+?\*\*|\[[^\]]+\]\([^)]+\))',value):
        if bit.startswith('**') and bit.endswith('**'):
            p.add_run(bit[2:-2]).bold=True
        elif bit.startswith('[') and '](' in bit:
            title,url=bit[1:-1].split('](',1)
            p.add_run(f' {title}（{url}）')
        else:
            p.add_run(bit)

def export_docx(text):
    d=Document()
    normal=d.styles['Normal']
    normal.font.name='Microsoft YaHei'
    normal.font.size=Pt(10.5)
    normal._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'微软雅黑')
    lines=text.splitlines()
    i=0
    while i<len(lines):
        line=lines[i]
        if line.startswith('|'):
            batch=[]
            while i<len(lines) and lines[i].startswith('|'):
                if not re.fullmatch(r'[\s|:\-]+',lines[i]):
                    batch.append([v.strip() for v in lines[i].strip('|').split('|')])
                i+=1
            t=d.add_table(rows=0,cols=len(batch[0]))
            t.style='Light Shading Accent 1'
            for row in batch:
                for c,value in zip(t.add_row().cells,row): c.text=value
            continue
        if line.startswith('#'):
            marker, value=line.split(' ',1)
            d.add_heading(value, len(marker)-1)
        elif line and not line.startswith('<!--'):
            add_inline(d.add_paragraph(),line)
        i+=1
    d.save(ROOT/'AI_CAPEX_美国经济影响_可编辑内容稿.docx')

if __name__=='__main__':
    text=REPORT.read_text()
    version=json.loads((ROOT/'data/run_metadata.json').read_text())['parameter_version']
    text=re.sub(r'^参数版本：.*$',f'参数版本：{version}',text,flags=re.M)
    annual=[row for row in rows(ROOT/'data/annual.csv') if row['year']<='2029']
    with (ROOT/'最终摘要表.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['parameter_version',*annual[0]])
        writer.writeheader()
        writer.writerows(dict(parameter_version=version,**row) for row in annual)
    computed=table()
    if SCENARIO_TABLE in text:
        text=text.replace(SCENARIO_TABLE,computed)
    else:
        text=re.sub(r'\| 情景 \| 政策 \| GDP金额差.+?(?=\n\n(?:### 设备降价|政策固定时))',
                    computed,text,flags=re.S)
    summary,equipment=equipment_report()
    text=re.sub(r'^\*\*(?:同样的名义降速可以对应方向相反的实际投资变化|设备降价后的岗位增量取决于物理投入)。\*\*.*$',summary,text,flags=re.M)
    block=f'<!-- EQUIPMENT_START -->\n\n{equipment}\n\n<!-- EQUIPMENT_END -->'
    if '<!-- EQUIPMENT_START -->' in text:
        text=re.sub(r'<!-- EQUIPMENT_START -->.*?<!-- EQUIPMENT_END -->',block,text,flags=re.S)
    REPORT.write_text(text)
    export_docx(text)
