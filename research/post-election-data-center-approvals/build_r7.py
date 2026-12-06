"""R7: identify the chart as verified case distribution while rebuilding coverage."""
import argparse
import build_r6 as r6
import build_r5 as r5

p=r5.prior
DATA=p.BASE/'data/r7'


def write(name,rows):
    (DATA/f'{name}.csv').write_text(p.csv_text(rows),encoding='utf-8-sig')


def base_inputs():
    water,_=p.supporting()
    states=r5.table('state_comparison')
    pa=r5.table('pa_tracker_summary',p.DATA)
    for row in pa[1:]:
        row[3:8]=map(int,row[3:8])
    return r5.figures(r5.evidence()),water,states,pa


def gallery(records,summary,extra=''):
    figures,water,states,pa=base_inputs()
    charts=r6.views(records,case_distribution=True)
    r6.html(records,charts,figures[1:],water,states,pa,version='R7',write_chart=write,summary=summary,coverage_extra=extra)
    return charts


def stage():
    return gallery(r6.evidence(),'已核17件是案例数，全年总量补全中。49周中42周无可核正值且覆盖待核，其余7周的全量同样未知。月、周案例数量不能用于比较选前后办理速度。')


if __name__=='__main__':
    stage()
