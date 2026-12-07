"""Claims on physical presentation pages 2–7."""


def add_claims(c):
    def ai(year, field):
        return c.ref("annual_ai_bridge.csv", field, year=year, scenario="base")

    def gdp(year, field="gdp_calendar_pct"):
        return c.ref("annual.csv", field, year=year, scenario="base")

    def expenditure(quarter, component):
        return c.ref("expenditure.csv", "contribution_pp", quarter=quarter,
                     component=component, scenario="base")

    def investment(year, field):
        return c.ref("ai_investment_mechanism_annual.csv", field, year=year)

    def stock(year, field):
        return c.ref("wealth_response_us_listed_annual.csv", field, year=year,
                     scenario="us_listed_stock_+10pct")

    base = "基准"
    slowdown = "投资温和降速相对基准"
    stock_scenario = "2027Q1美国上市股票相对基准额外上涨10%"
    real_bn = "十亿美元，2017年不变价，实际全年流量"
    real_100m = "亿美元，2017年不变价，实际全年流量"
    growth_pp = "百分点，全年实际GDP增速"

    for year, displayed in (("2024", "0.11"), ("2025", "0.22"), ("2026", "0.37")):
        c.add(2, "AI合计拉动实际GDP增速", year, base, growth_pp,
              displayed, "a", ai(year, "ai_total_pp"))
    c.add(2, "美国全年实际GDP增速", "2026", base, "%，全年同比",
          "2.45", "a", gdp("2026"))
    c.add(2, "AI合计贡献占全年实际GDP增速", "2026", base, "%",
          "15", "100*a/b", ai("2026", "ai_total_pp"), gdp("2026"))
    c.add(2, "扣进口的AI投资净贡献占AI合计贡献", "2026", base, "%",
          "88", "100*a/b", ai("2026", "ai_direct_pp"), ai("2026", "ai_total_pp"))

    for year, displayed in (("2027", "2.92"), ("2028", "2.17"), ("2029", "2.01")):
        c.add(3, "美国全年实际GDP增速", year, base, "%，全年同比",
              displayed, "a", gdp(year))
    for quarter, displayed in (("2027Q1", "3.80"), ("2027Q2", "2.83"),
                               ("2027Q3", "2.56"), ("2027Q4", "2.11")):
        c.add(3, "美国季度实际GDP增速", quarter, base, "%，季度环比折年",
              displayed, "a", c.ref("quarterly_ai_bridge.csv", "gdp_qoq_saar_pct",
                                    quarter=quarter, scenario="base"))
    c.add(3, "净出口对季度实际GDP增速的贡献较前季改善", "2027Q1对2026Q4", base,
          "百分点，季度环比折年贡献的前后季差", "1.95", "a+b-c-d",
          expenditure("2027Q1", "exports"), expenditure("2027Q1", "imports"),
          expenditure("2026Q4", "exports"), expenditure("2026Q4", "imports"))

    c.add(4, "美国境内AI投资", "2027", base, real_bn,
          "468.2", "a", investment("2027", "base_ai_investment_bn"))
    c.add(4, "AI投资对应进口", "2027", base, real_bn,
          "205.0", "a", investment("2027", "base_ai_import_bn"))
    c.add(4, "AI投资对应进口占投资", "2027", base, "%，实际金额比",
          "43.8", "100*a/b", investment("2027", "base_ai_import_bn"),
          investment("2027", "base_ai_investment_bn"))
    c.add(4, "AI国内净投入", "2027", base, real_bn,
          "263.2", "a-b", investment("2027", "base_ai_investment_bn"),
          investment("2027", "base_ai_import_bn"))
    for label, field, displayed in (
        ("AI投资减少额", "ai_investment_loss_bn", "25.0"),
        ("相关进口减少额", "ai_import_saving_bn", "10.9"),
        ("AI国内净投入减少额", "ai_domestic_loss_bn", "14.1"),
    ):
        c.add(4, label, "2027", slowdown, real_bn, displayed, "a", investment("2027", field))

    for year, prior_year, rate, level, increment in (
        ("2027", "2026", "87.3", "468", "218.2"),
        ("2028", "2027", "27.7", "598", "129.7"),
        ("2029", "2028", "10.8", "663", "64.8"),
    ):
        c.add(5, "美国实际AI投资同比增速", year, base, "%，全年同比",
              rate, "100*(a/b-1)", ai(year, "ai_real_bn"), ai(prior_year, "ai_real_bn"))
        c.add(5, "美国实际AI投资规模", year, base, real_bn,
              level, "a", ai(year, "ai_real_bn"))
        c.add(5, "美国实际AI投资较前一年增加额", year, base, real_bn,
              increment, "a-b", ai(year, "ai_real_bn"), ai(prior_year, "ai_real_bn"))

    c.add(6, "年度股票财富消费倾向", "年度流量", "财富中心设定", "%",
          "1.5", "100*a", c.param("wealth_calibration.json", "center.mpc"))
    c.add(6, "中心财富参数的兑现季度数", "冲击后兑现期", "财富中心设定", "季度",
          "6", "a", c.param("wealth_calibration.json", "center.weights"))
    for year, displayed in (("2027", "0.023"), ("2028", "0.045")):
        c.add(6, "AI股票财富渠道拖累GDP增速的幅度", year, base, growth_pp,
              displayed, "-a", ai(year, "ai_wealth_pp"))

    c.add(7, "美股价格相对基准额外涨幅", "2027Q1", stock_scenario, "%",
          "10", "a", stock("2027", "price_shock_pct"))
    c.add(7, "美国居民持有美股的名义财富增量", "2027Q1", stock_scenario, "万亿美元，名义存量",
          "4.76", "a*b/100000", stock("2027", "base_shock_quarter_end_holdings_nominal_bn"),
          stock("2027", "price_shock_pct"))
    for year, consumption, growth in (("2027", "173", "0.058"), ("2028", "520", "0.088")):
        c.add(7, "实际消费增量，含进口", year, stock_scenario, real_100m,
              consumption, "10*a", stock(year, "wealth_pce_gross_change_bn"))
        c.add(7, "实际GDP增速增量，已抵消进口", year, stock_scenario, growth_pp,
              growth, "a", stock(year, "gdp_growth_change_pp"))
