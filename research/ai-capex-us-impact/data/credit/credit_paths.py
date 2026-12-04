"""Map synthetic, incremental cash stresses to model inputs. No default probabilities."""
from pathlib import Path
import csv
import json
import math

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / 'credit_inputs.json').read_text())
QUARTERS = [f'{2027 + t // 4}Q{1 + t % 4}' for t in range(20)]
OP_FIELDS = [
    'received_customer_cash_loss', 'debt_due', 'rollover_fraction',
    'operator_capex_deferrable', 'sponsor_capex_deferrable',
]

def write(name, rows):
    with (ROOT / name).open('w', newline='') as file:
        out = csv.DictWriter(file, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)

def simulate(name, values):
    excess_cash = values['starting_operator_cash_above_minimum']
    free_credit = values['drawable_new_credit_ceiling']
    guarantee_capacity = values['guarantee_remaining_limit']
    sponsor_cash = values['starting_sponsor_cash_above_minimum']
    service_gap = 0.0
    spread = 0.0
    for t, quarter in enumerate(QUARTERS):
        operating_inputs = {
            field: values[field][t] if t < len(values[field]) else
            (1.0 if field == 'rollover_fraction' else 0.0)
            for field in OP_FIELDS
        }
        receipt_gap = operating_inputs['received_customer_cash_loss']
        failed_rollover = operating_inputs['debt_due'] * (1 - operating_inputs['rollover_fraction'])
        pre_bridge_need = receipt_gap + failed_rollover
        used_cash = min(excess_cash, pre_bridge_need)
        excess_cash -= used_cash
        drawn = min(free_credit, pre_bridge_need - used_cash)
        free_credit -= drawn
        pre_guarantee_need = max(0.0, pre_bridge_need - used_cash - drawn)
        # Limit the payment by eligible customer cash flows and remaining capacity.
        called = min(receipt_gap * values['guarantee_eligible_share'],
                     guarantee_capacity, pre_guarantee_need)
        sponsor_cash_used = min(sponsor_cash, called)
        sponsor_shortfall = called - sponsor_cash_used
        sponsor_capex_stop = min(operating_inputs['sponsor_capex_deferrable'], sponsor_shortfall)
        paid = sponsor_cash_used + sponsor_capex_stop
        sponsor_cash -= sponsor_cash_used
        guarantee_capacity -= paid
        post_guarantee_need = pre_guarantee_need - paid
        operator_capex_stop = min(operating_inputs['operator_capex_deferrable'], post_guarantee_need)
        unmet = max(0.0, post_guarantee_need - operator_capex_stop)
        # Stress priority: assign the remaining cash gap to failed debt rollover
        # up to the actual debt due. Excess unmet cash is not a loan loss.
        unpaid_due_debt = min(failed_rollover, unmet)
        lender_loss = unpaid_due_debt * (1 - values['creditor_recovery'])
        this_spread = (
            CONFIG['credit_spread_persistence'] * spread
            + CONFIG['private_credit_haircut_spread_bp_per_bn_lender_loss'] * lender_loss
        )
        assert math.isclose(pre_bridge_need,
                            used_cash + drawn + paid + operator_capex_stop + unmet,
                            abs_tol=1e-10)
        assert math.isclose(paid, sponsor_cash_used + sponsor_capex_stop, abs_tol=1e-10)
        assert min(excess_cash, free_credit, guarantee_capacity, sponsor_cash) >= -1e-10
        yield dict(
            scenario=name, quarter=quarter,
            investment_gap_real_bn=-(operator_capex_stop + sponsor_capex_stop),
            service_pce_gap_real_bn=-service_gap * CONFIG['pce_share_of_lost_services'],
            service_exports_gap_real_bn=-service_gap * CONFIG['export_share_of_lost_services'],
            residual_credit_spread_bp=this_spread,
            lender_net_loss_real_bn=lender_loss,
            sponsor_shortfall_real_bn=sponsor_shortfall,
            customer_cash_receipts_loss_real_bn=receipt_gap,
            uncovered_debt_rollover_real_bn=failed_rollover,
            starting_stress_funding_need_real_bn=pre_bridge_need,
            operator_cash_used_real_bn=used_cash,
            operator_credit_draw_real_bn=drawn,
            guarantee_called_real_bn=called,
            guarantee_paid_real_bn=paid,
            sponsor_guarantee_unpaid_real_bn=called-paid,
            guarantee_capacity_remaining_real_bn=guarantee_capacity,
            operator_capex_cut_real_bn=operator_capex_stop,
            sponsor_capex_cut_real_bn=sponsor_capex_stop,
            unfilled_cash_real_bn=unmet,
            defaulted_due_debt_real_bn=unpaid_due_debt,
            service_output_loss_real_bn=service_gap,
            service_intermediate_or_unallocated_loss_real_bn=service_gap * (
                1 - CONFIG['pce_share_of_lost_services'] - CONFIG['export_share_of_lost_services']
            ),
        )
        spread = this_spread
        service_gap = min(
            values['lost_service_bn_quarterly_ceiling'],
            CONFIG['service_opening_fraction_loss_carry'] * service_gap
            + unmet * values['service_interruption_per_bn_unfunded'],
        )

if __name__ == '__main__':
    rows = [row for case, policy in CONFIG['scenarios'].items()
            for row in simulate(case, policy)]
    zero = CONFIG['scenarios']['credit_isolated'].copy()
    zero.update(received_customer_cash_loss=[0], rollover_fraction=[1], debt_due=[0])
    assert all(all(value == 0 for key, value in row.items() if key not in {'scenario', 'quarter'})
               for row in simulate('zero_test', zero))
    assert len(rows) == 60
    summaries = []
    for case, policy in CONFIG['scenarios'].items():
        for year in range(2027, 2032):
            chosen = [row for row in rows if row['scenario'] == case and row['quarter'][:4] == str(year)]
            summaries.append(dict(
                scenario=case, label=policy['label'], year=year,
                **{field: sum(row[field] for row in chosen) for field in
                   ['investment_gap_real_bn', 'service_pce_gap_real_bn',
                    'service_exports_gap_real_bn', 'lender_net_loss_real_bn',
                    'guarantee_paid_real_bn', 'operator_capex_cut_real_bn', 'sponsor_capex_cut_real_bn']},
                peak_residual_credit_spread_bp=max(row['residual_credit_spread_bp'] for row in chosen),
            ))
    write('credit_scenario_paths.csv', rows)
    write('credit_scenario_annual.csv', summaries)
