"""R7: identify the chart as verified case distribution while rebuilding coverage."""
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


def gallery(records,summary,extra='',version='R7'):
    figures,water,states,pa=base_inputs()
    charts=r6.views(records,case_distribution=True)
    r6.html(records,charts,figures[1:],water,states,pa,version=version,write_chart=write,summary=summary,coverage_extra=extra)
    return charts


def stage():
    return gallery(r6.evidence(),'已核17件是案例数，全年总量补全中。49周中42周无可核正值且覆盖待核，其余7周的全量同样未知。月、周案例数量不能用于比较选前后办理速度。')


def annual_evidence():
    records=r6.evidence()
    verified_rn={'182467':'RN112247101','185023':'RN112510524'}
    for row in records:
        rn=verified_rn.get(row['档案号'].split(' / ')[0])
        if rn:
            row['RN']=rn
            action=row['项目号'] or row['档案号']
            row['去重键']=' / '.join((rn,action,row['决定动作'],row['决定日']))
    return records


def final(version='R7'):
    records=sorted(annual_evidence()+p.read('additional_actions',DATA),key=lambda row:(row['决定日'],row['档案号']))
    assert len({r['去重键'] for r in records})==len(records)
    count=sum(r6.selected(r,'all') for r in records)
    active=sum(row[5] is not None for row in r6.summarize(records,'weekly','all')[1:])
    summary=(f'截至12月6日已核{count}件案例，全年总数未知。49周中{49-active}周暂无可核正值，其余{active}周也未核齐。'
             '11月恢复正常审查并有实际出件。现有案例不能用来比较选前后审批速度。')
    def table(name):
        rows=p.read(name,DATA)
        return [list(rows[0]),*[list(row.values()) for row in rows]]
    tabs=[('各月覆盖','monthly_coverage'),('固定许可样本','frame_keys'),('检索索引','permit_queries'),
          ('许可月度覆盖','coverage_matrix'),('终局分类核查','action_triage'),('独立逐许可复核','independent_permit_checks'),
          ('Title V签发生效','titlev_signed'),('Title V线索','titlev_leads'),('Title V场址反查','titlev_reverse_registry')]
    extra=f'<details class="aux"><summary>{version}覆盖核查及数据下载</summary>'
    extra+='<p>个案复核完成。全年审批总量及选前后提速研究未完成，仍缺官方完整历史、全分页和ASCII导出。逐许可索引查询仅用于发现案卷，未覆盖任何一组完整的年度历史。原登记池命中16个已知主许可号中的5个，漏掉12件已知动作。运行许可单列。</p>'
    for label,file in (tabs[0],tabs[4],tabs[5],tabs[6]):
        extra+=f'<h3>{label}</h3>'+p.html_table(table(file))
    base='https://github.com/harry1924/AI-data-center/tree/codex/post-election-data-center-approvals/research/post-election-data-center-approvals/data/r7'
    extra+=f'<p><a href="{base}">查看完整许可月度覆盖矩阵、检索日志和CSV</a></p>'
    if version=='R8':
        repo=base.rsplit('/',1)[0]
        extra+=f'<p>R8直接查询未能完成官方历史试点。<a href="{repo}/r8">官方请求与原始响应</a></p>'
    charts=gallery(records,summary,extra+'</details>',version)
    for (mode,grade),(_,rows,_) in charts.items():
        write(mode+{'all':'','案卷直证':'_direct','外部交叉':'_cross'}[grade],rows)
    annual=r6.summarize(records,'annual_daily','all')
    write('annual_daily',[['日期',*annual[0][2:]],*[[a,*d] for a,_,*d in annual[1:]]])
    fields=r6.FIELDS
    write('air_decisions',[fields,*[[item.get(k,'') for k in fields] for item in records]])
    write('source_index',[['去重键','决定原件','关联依据链接'],*[[x['去重键'],x['动作原件'],x['交叉依据']] for x in records]])
    figs,water,states,pa=base_inputs()
    r6.sheets(records,charts,figs,water,states,pa,version=version,summary=summary+' 个案复核完成。全年审批总量及选前后提速研究未完成，仍缺官方完整历史、全分页和ASCII导出。',
              supplements=[(label,table(name)) for label,name in tabs])


if __name__=='__main__':
    final()
