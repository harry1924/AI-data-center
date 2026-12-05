"""Independent household owner-occupied housing wealth and PCE support bridge."""

import csv
import functools
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "housing"
PARAMETERS = ROOT / "data" / "housing_wealth_parameters.json"


def quarter_step(q, offset):
    sequence = int(q[:4]) * 4 + int(q[5]) - 1 + offset
    y, q_zero = divmod(sequence, 4)
    return f"{y}Q{q_zero + 1}"


def quarter(date):
    return f"{date[:4]}Q{(int(date[5:7]) - 1) // 3 + 1}"


def read_data(name, delimiter=","):
    with (RAW / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


@functools.lru_cache(maxsize=1)
def config():
    return json.loads(PARAMETERS.read_text(encoding="utf-8"))


def specification(spec):
    p = config()
    item = p["specs"][spec] if isinstance(spec, str) else spec
    annual_mpc = item.get("annual_mpc", p["central_annual_mpc"])
    weights = tuple(item.get("lags", p["calibrated_lag_q0_to_q7"]))
    if annual_mpc < 0 or any(w < 0 for w in weights) or abs(sum(weights) - 1) > 1e-9:
        raise ValueError("Invalid housing MPC or lag distribution")
    return annual_mpc, weights


def read_alfred(name, divisor):
    data = read_data(f"{name}.csv")
    col = name + "_20261204"
    return {quarter(x["observation_date"]): float(x[col]) / divisor
            for x in data if x[col] not in ("", ".")}


@functools.lru_cache(maxsize=1)
def inputs():
    raw_stock = read_data("z1_S1M_b.csv")
    owner_stock = {}
    for row in raw_stock:
        owner_value = row["LM155035015.Q"]
        if owner_value not in ("ND", ""):
            owner_stock[row["date"].replace(":", "")] = float(owner_value) / 1_000
    hpi = {f"{r['year']}Q{r['qtr']}": float(r["index_po_seasonally_adjusted"])
           for r in read_data("fhfa_po_quarterly.txt", "\t") if r["division"] == "USA"}
    pce_price = read_alfred("DPCERD3Q086SBEA", 100)
    official_revaluation = read_alfred("BOGZ1FR155035015Q", 1_000)
    owner_equity = read_alfred("OEHRENWBSHNO", 1_000)
    settings = config()
    assert max(owner_stock) == max(official_revaluation) == max(owner_equity) == settings["last_observed_z1_quarter"]
    assert min(hpi) == settings["first_fhfa_quarter"]
    assert max(hpi) == max(pce_price) == settings["last_observed_fhfa_quarter"]
    return owner_stock, hpi, pce_price, official_revaluation, owner_equity


class HousingState:
    """Tracks price-only real housing revaluations. No new asset volumes or debt flows."""

    def __init__(self, spec="central"):
        self.annual_mpc, self.lags = specification(spec)
        self.gross_goods_share = config()["gross_goods_share"]
        self.gross_import_share = config()["gross_import_share"]
        self.last_quarter = None
        self.owner_stock_nominal_bn = None
        self.hpi = None
        self.pce_price = None
        self.cumulative_gain = []
        self.rows = {}

    @classmethod
    def from_history(cls, spec="central", through="2026Q3"):
        state = cls(spec)
        stock, hpi, deflator, published_revaluation, equity = inputs()
        for q in sorted(hpi):
            if q > through:
                break
            state._accept(q, hpi[q], deflator[q], stock.get(q),
                          published_revaluation.get(q), equity.get(q),
                          "price_observed_exposure_marked" if q not in stock else "price_and_exposure_observed")
        if state.last_quarter != through:
            raise ValueError(f"Housing history through {through} unavailable")
        return state

    def _accept(self, q, hpi, pce_price, owner_stock=None, official_reval=None, equity=None, status="forecast"):
        initialized = self.last_quarter is not None
        if initialized and q != quarter_step(self.last_quarter, 1):
            raise ValueError(f"Missing or repeated quarterly housing observation {q}")
        assert hpi > 0 and pce_price > 0
        if initialized:
            hpi_ratio = hpi / self.hpi
            previous_nominal_exposure = self.owner_stock_nominal_bn
            nominal_gain = previous_nominal_exposure * (hpi_ratio - 1)
            real_gain = previous_nominal_exposure * (hpi_ratio / pce_price - 1 / self.pce_price)
            nominal_stock = previous_nominal_exposure * hpi_ratio if owner_stock is None else owner_stock
            cum = self.cumulative_gain[-1] + real_gain
        else:
            assert owner_stock is not None
            hpi_ratio, nominal_gain, real_gain, cum = 1.0, 0.0, 0.0, 0.0
            nominal_stock = owner_stock

        self.cumulative_gain.append(cum)
        wealth = sum(
            w * self.cumulative_gain[-1 - i]
            for i, w in enumerate(self.lags) if i < len(self.cumulative_gain)
        )
        # annual_mpc times a real stock is annual-rate real consumption, not a quarterly flow.
        gross = self.annual_mpc * wealth
        goods = self.gross_goods_share * gross
        imports = self.gross_import_share * gross
        row = dict(
            quarter=q,
            housing_status=status,
            housing_price_index=hpi,
            housing_price_growth_saar=100 * (hpi_ratio ** 4 - 1),
            housing_pce_price_index_2017_100=100 * pce_price,
            housing_owner_real_estate_nominal_bn=nominal_stock,
            housing_homeowners_equity_nominal_bn=equity,
            housing_z1_revaluation_nominal_bn_nsa=official_reval,
            housing_model_nominal_price_gain_bn=nominal_gain,
            housing_model_real_price_gain_bn=real_gain,
            housing_cumulative_real_gain_bn=cum,
            housing_lagged_real_gain_state_bn=wealth,
            housing_consumption_saar_bn=gross,
            housing_goods_saar_bn=goods,
            housing_services_saar_bn=gross-goods,
            housing_import_saar_bn=imports,
            housing_domestic_pce_saar_bn=gross-imports,
        )
        self.last_quarter = q
        self.hpi = hpi
        self.pce_price = pce_price
        self.owner_stock_nominal_bn = nominal_stock
        self.rows[q] = row
        return row

    def step(self, quarter, housing_growth_saar, pce_inflation_saar):
        """Consume nominal housing and PCE prices measured in percent q/q SAAR."""
        if self.last_quarter is None:
            raise ValueError("Initialize with HousingState.from_history")
        if min(housing_growth_saar, pce_inflation_saar) <= -100:
            raise ValueError("Price growth must exceed -100 percent SAAR")
        hpi = self.hpi * (1 + housing_growth_saar / 100) ** .25
        pce = self.pce_price * (1 + pce_inflation_saar / 100) ** .25
        status = "housing_assumption_nowcast" if quarter == "2026Q4" else "forecast"
        return self._accept(quarter, hpi, pce, status=status)


def housing_history(spec="central"):
    return HousingState.from_history(spec).rows


def write(name, rows):
    with (ROOT / "data" / name).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=tuple(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    write("housing_wealth_history.csv", list(housing_history().values()))
    # Module-only diagnostic paths. The macro engine runs full sensitivity itself.
    p = json.loads((ROOT / "data" / "parameters.json").read_text(encoding="utf-8"))
    scenario_q = [quarter_step("2026Q4", i) for i in range(len(p["baseline_policy"]["housing_growth"]))]
    center = p["baseline_policy"]["housing_growth"]
    projection = []
    for spec in config()["specs"]:
        housing = HousingState.from_history(spec)
        for q, rate in zip(scenario_q, center):
            projection.append(dict(spec=spec, price_path="baseline", **housing.step(q, rate, 2.5)))
    for scenario, rate in config()["price_diagnostics_nominal_saar"].items():
        housing = HousingState.from_history()
        for q in scenario_q:
            projection.append(dict(spec="central", price_path=scenario, **housing.step(q, rate, 2.5)))
    write("housing_wealth_module_paths.csv", projection)
