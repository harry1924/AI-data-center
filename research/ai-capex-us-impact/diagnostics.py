"""Illustrative standalone borrower liquidation, rates and accounting tests."""

def add_borrowers(book, data_dir, read):
    raw = read(data_dir/'parameters/borrowers.csv')
    ws = book.add_worksheet('贷款压力示例')
    ws.set_zoom(100); ws.hide_gridlines(2); ws.freeze_panes(2,1)
    ws.set_column('A:V',17)
    ws.write(0,0,'合成借款人测试。单位十亿美元。经营现金流已扣除的利息、经营租赁不重复扣除。')
    ws.write_row(1,0,[*raw[0],'再融资前缺口','再融资后缺口','抵押折价','有担保回收','无担保回收','信用损失'])
    for i,row in enumerate(raw,2):
        vals=[row['issuer_type'],*[float(x) for k,x in row.items() if k!='issuer_type']]
        ws.write_row(i,0,vals)
        r=i+1
        cash,credit,ocf,maint,project,_,_,lease,debt,commit,refi,asset,secured,unsecured,guarantee=vals[1:]
        gap=maint+project+lease+debt+commit-cash-credit-ocf
        secured_recovery=min(secured,asset*.55+guarantee)
        unsecured_recovery=min(unsecured,max(0,asset*.55-secured))
        formulas=[
            (f'=MAX(0,E{r}+F{r}+I{r}+J{r}+K{r}-B{r}-C{r}-D{r})',max(0,gap)),
            (f'=MAX(0,Q{r}-L{r})',max(0,gap-refi)),
            (None,.45),
            (f'=MIN(N{r},M{r}*(1-S{r})+P{r})',secured_recovery),
            (f'=MIN(O{r},MAX(0,M{r}*(1-S{r})-N{r}))',unsecured_recovery),
            (f'=N{r}+O{r}-T{r}-U{r}',secured+unsecured-secured_recovery-unsecured_recovery)]
        for j,(form,value) in enumerate(formulas,16):
            if form: ws.write_formula(i,j,form,None,value)
            else: ws.write_number(i,j,value)
    notes=[
        ['路径','流动性缓冲','实际后果','如何计入总量'],
        ['展期','延长到期降低当期偿付','新项目可延迟','若延期已在AI路径，外溢只计其他项目'],
        ['产权转让并继续运营','转让收入归债权人','原有云服务继续','折价只进入债权损失'],
        ['大厂接手','经营现金流更强','继续施工或重排容量','按真实资产施工时点计入'],
        ['破产停工','融资缺口超可变现资产','未执行工程延期或取消，部分存量合同转移','通过实体停工、信用供给和消费进入'],
        ['电费示例','固定成本70、初始用量100、边际成本0.30','用量降10%，全额回收时均价从1升至1.0778','若固定成本回收减至56，均价为0.9222']
    ]
    for i,row in enumerate(notes,10): ws.write_row(i,0,row)
    ws.write_formula(15,4,'=70/90+0.30',None,70/90+.3)
    ws.write_formula(15,5,'=56/90+0.30',None,56/90+.3)
