"""Claims on physical presentation pages 8–13."""


def add_claims(c):
    def stock(scope, field):
        return c.ref("wealth_response_annual.csv", field, year="2028",
                     scope=scope, price_shock_pct="10")

    def ai(year, field):
        return c.ref("annual_ai_bridge.csv", field, year=year, scenario="base")

    def investment(year, field):
        return c.ref("ai_investment_mechanism_annual.csv", field, year=year)

    def shock(year, scenario, field):
        return c.ref("ai_shock_annual.csv", field, year=year, scenario=scenario)

    def severe(year, field):
        return c.ref("ai_stress_annual.csv", field, year=year,
                     investment_case="-20", stock_drop_pct="30")

    def zero_investment(field):
        return c.ref("capex_sensitivity_chart_annual.csv", field,
                     investment_case="0", stock_drop_pct="0")

    base = "基准"
    growth = "%，实际GDP全年同比"
    growth_pp = "百分点，全年实际GDP增速"
    positive_loss = "百分点，全年实际GDP增速降幅取正"
    real_bn_loss = "十亿美元，2017年不变价，累计产出损失取正"
    stock_ai = "2027Q1 AI八家公司股票相对基准额外上涨10%"
    stock_all = "2027Q1居民全部上市股票含海外相对基准额外上涨10%"
    slower = "I：2027年AI投资实际增速较基准低10个百分点"
    zero = "2027全年实际AI投资零增长、无额外股价冲击"
    joint = "IW：2027年AI投资实际增速较基准低10个百分点，AI篮子额外下跌20%"
    stress = "2027全年实际AI投资同比下降20%，AI股票额外下跌30%"

    for scope, scenario in (("ai_basket", stock_ai), ("all_listed", stock_all)):
        c.add(8, "股价相对基准额外上涨幅度", "2027Q1", scenario, "%",
              "10", "a", stock(scope, "price_shock_pct"))
    c.add(8, "AI股票篮子覆盖公司数", "2026Q4估值、2027Q1施加冲击", stock_ai, "家",
          "8", "a", c.count("ai_wealth_basket_coverage.csv", "ticker"))
    for scope, scenario, wealth, effect in (("ai_basket", stock_ai, "1.08", "0.020"),
                                             ("all_listed", stock_all, "5.59", "0.103")):
        c.add(8, "居民对应股票名义财富增量", "2027Q1", scenario, "万亿美元，名义存量",
              wealth, "a/1000", stock(scope, "shock_wealth_change_nominal_bn"))
        c.add(8, "相对基准全年实际GDP增速增量", "2028", scenario, growth_pp,
              effect, "a", stock(scope, "gdp_growth_change_pp"))
    c.add(8, "全部上市股票GDP增速影响约为AI篮子的五倍", "2028",
          "相同额外上涨10%，居民全部上市股票含海外相对于AI八股", "倍",
          "5", "a/b", stock("all_listed", "gdp_growth_change_pp"),
          stock("ai_basket", "gdp_growth_change_pp"))

    for year, displayed in (("2027", "0.469"), ("2028", "0.275")):
        c.add(9, "AI合计对全年实际GDP的增长贡献", year, base, growth_pp,
              displayed, "a", ai(year, "ai_total_pp"))
    c.add(9, "AI合计增长贡献降幅", "2028对2027", base, positive_loss,
          "0.194", "a-b", ai("2027", "ai_total_pp"), ai("2028", "ai_total_pp"))
    c.add(9, "实际GDP全年增速降幅", "2028对2027", base, positive_loss,
          "0.757", "a-b", ai("2027", "gdp_calendar_pct"), ai("2028", "gdp_calendar_pct"))
    c.add(9, "AI贡献变化占GDP降速的比例，约四分之一", "2028对2027", base, "%",
          "25.7", "100*a/b", ai("2028", "yoy_change_ai_total_pp"),
          ai("2028", "yoy_change_gdp_calendar_pct"))
    c.add(9, "非AI余项增长贡献降幅", "2028对2027", base, positive_loss,
          "0.563", "a-b", ai("2027", "non_ai_pp"), ai("2028", "non_ai_pp"))
    c.add(9, "AI合计增长贡献再降幅", "2029对2028", base, positive_loss,
          "0.117", "a-b", ai("2028", "ai_total_pp"), ai("2029", "ai_total_pp"))

    c.add(10, "相对基准的AI投资增速放缓幅度", "2027", slower, "百分点，降幅取正",
          "10", "-a", investment("2027", "ai_investment_growth_change_pp"))
    c.add(10, "标题中GDP增速减少约0.05个百分点", "2027", slower, positive_loss,
          "0.05", "-a", shock("2027", "I", "gdp_growth_diff_pp"))
    c.add(10, "全年实际AI投资增速", "2027", base, "%，全年同比",
          "87.3", "a", investment("2027", "base_ai_investment_growth_pct"))
    c.add(10, "全年实际AI投资增速", "2027", slower, "%，全年同比",
          "77.3", "a", investment("2027", "scenario_ai_investment_growth_pct"))
    for year, displayed in (("2027", "0.051"), ("2028", "0.031")):
        c.add(10, "相对基准的全年实际GDP增速减少", year, slower, positive_loss,
              displayed, "-a", shock(year, "I", "gdp_growth_diff_pp"))
    c.add(10, "条件设定：全年实际AI投资零增长", "2027", zero, "%，全年同比",
          "0", "a", zero_investment("ai_growth_2027_pct"))
    c.add(10, "全年实际GDP增速", "2027", zero, growth,
          "2.47", "a", zero_investment("gdp_2027"))
    c.add(10, "四季度实际GDP增速", "2027Q4", zero, "%，季度环比折年",
          "1.25", "a", c.ref("capex_sensitivity_chart_quarterly.csv", "gdp_0",
                           stock_drop_pct="0", quarter="2027Q4"))
    c.add(10, "全年实际GDP增速", "2028", zero, growth,
          "1.90", "a", zero_investment("gdp_2028"))

    c.add(11, "标题中全年实际GDP增速减少约0.08个百分点", "2027", joint, positive_loss,
          "0.08", "-a", shock("2027", "IW", "gdp_growth_diff_pp"))
    c.add(11, "组合条件：AI投资增速相对基准下降幅度", "2027", joint, "百分点，降幅取正",
          "10", "-a", investment("2027", "ai_investment_growth_change_pp"))
    c.add(11, "组合条件：AI股票价格相对基准额外下跌", "2027Q1", joint, "%，跌幅取正",
          "20", "100*(1-a)", c.param("wealth_calibration.json",
                                    "price_shock_W.ai_price_level_multiplier"))
    for scenario, label, displayed in (("B", base, "2.92"), ("IW", joint, "2.84")):
        c.add(11, "全年实际GDP增速", "2027", label, growth,
              displayed, "a", shock("2027", scenario, "gdp_calendar_pct"))
    for year, displayed in (("2027", "0.078"), ("2028", "0.071")):
        c.add(11, "相对基准的全年实际GDP增速减少", year, joint, positive_loss,
              displayed, "-a", shock(year, "IW", "gdp_growth_diff_pp"))
    c.add(11, "全年实际GDP增速", "2028", joint, growth,
          "2.09", "a", shock("2028", "IW", "gdp_calendar_pct"))

    c.add(12, "严重联合情景实际AI投资同比下降幅度", "2027", stress, "%，降幅取正",
          "20", "-a", severe("2027", "ai_investment_growth_2027_pct"))
    c.add(12, "严重联合情景AI股票额外下跌幅度", "2027Q1", stress, "%，跌幅取正",
          "30", "a", severe("2027", "stock_drop_pct"))
    c.add(12, "全年实际GDP增速", "2028", base, growth,
          "2.17", "a", shock("2028", "B", "gdp_calendar_pct"))
    c.add(12, "全年实际GDP增速", "2028", stress, growth,
          "1.72", "a", severe("2028", "gdp_calendar_pct"))
    c.add(12, "全年平均实际GDP水平较基准低的幅度", "2029", stress, "%，水平损失取正",
          "0.92", "-a", severe("2029", "gdp_level_diff_pct"))
    c.add(12, "实际产出累计减少额", "2027-2029", stress, real_bn_loss,
          "646", "-a", severe("2029", "cumulative_real_output_diff_bn"))

    c.add(13, "全年实际GDP增速较基准多增", "2029", joint, growth_pp,
          "0.026", "a", shock("2029", "IW", "gdp_growth_diff_pp"))
    c.add(13, "全年平均实际GDP水平较基准低的幅度", "2029", joint, "%，水平损失取正",
          "0.12", "-a", shock("2029", "IW", "gdp_level_diff_pct"))
    c.add(13, "实际产出累计减少额", "2027-2029", joint, real_bn_loss,
          "88.3", "-a", shock("2029", "IW", "cumulative_real_output_diff_bn"))
