"""Compute two deterministic controls from the allowed public statement packets."""
import argparse
import hashlib
import json
from pathlib import Path


DEV = ('2024-06-12', '2025-04-16')


class Packet:
    def __init__(self, data):
        self.rows = {row['id']: row for row in data['rows']}
        self.notes = {note['id']: note for note in data['notes']}
        self.date = data['case_date']
        self.task = data['task']
        self.synthetic = data['synthetic']

    def value(self, row, column='today'):
        return self.rows[row]['cells'][column]

    def cell(self, row, column='today'):
        return {'row': row, 'column': column, 'value': self.value(row, column)}

    def cells(self, names, column='today'):
        return [self.cell(name, column) for name in names]

    def note(self, name):
        assert name in self.notes
        return {'row': name, 'column': 'note', 'value': name}


def answer(numbers, evidence, explanation):
    return {'numbers': numbers, 'evidence': evidence, 'explanation': explanation}


def cash(p):
    val = p.value
    movement = val('I_CLOSE') - val('I_OPEN')
    debt = val('II_ISS') - val('II_RED')
    nondebt = val('II_DEP') - val('II_WD')
    difference = movement - debt - nondebt
    direction = lambda n: 'raised' if n > 0 else 'reduced' if n < 0 else 'left unchanged'
    reconciliation = (f'The {difference:+,} residual is consistent with rounding of the displayed millions.' if difference else
                      'The zero residual reconciles the reported movement at the displayed precision. Individual postings cannot be audited from these totals.')
    return answer({'cash_change': movement, 'financing': debt, 'nondebt': nondebt, 'residual': difference},
                  p.cells(('I_CLOSE', 'I_OPEN', 'II_ISS', 'II_RED', 'II_DEP', 'II_WD')) + [p.note('ROUND')],
                  f'On {p.date}, close less open was {movement:+,} million. Debt financing {direction(debt)} cash by {abs(debt):,} million. '
                  f'The pre-debt deposits less withdrawals {direction(nondebt)} cash by {abs(nondebt):,} million. {reconciliation}')


def debt(p):
    bridges = {}
    signed_adjustments = {}
    cited = []
    for side in ('BI', 'BR'):
        gross_name = f'{side}_GROSS'
        amount = p.value(gross_name)
        cited.append(gross_name)
        for row_id, row in p.rows.items():
            if not row_id.startswith(f'{side}_') or row_id == gross_name:
                continue
            raw = p.value(row_id)
            if raw == 0:
                continue
            signed = -raw if row['label'].rstrip().endswith('(-)') else raw
            amount += signed
            signed_adjustments[row_id] = signed
            cited.append(row_id)
        bridges[side] = amount
    largest = max(signed_adjustments, key=lambda k: abs(signed_adjustments[k]))
    largest_side = 'issues' if largest.startswith('BI_') else 'redemptions'
    issue, redemption = bridges['BI'], bridges['BR']
    check_i, check_r = p.value('II_ISS'), p.value('II_RED')
    net = issue - redemption
    return answer({'gross_issues': p.value('BI_GROSS'), 'issue_cash': issue, 'redemption_cash': redemption,
                   'net_cash': net, 'largest_adjustment': signed_adjustments[largest]},
                  p.cells(cited + ['II_ISS', 'II_RED']) + [p.note('ROUND'), p.note('FACE')],
                  f'On {p.date} the largest absolute adjustment was on the {largest_side} side of Table III-B: '
                  f'{largest}, {p.rows[largest]["label"]}, contributed {signed_adjustments[largest]:+,} million to that side. '
                  f'The issues bridge gives {issue:,} versus the Table II cash control of {check_i:,} '
                  f'(reconstruction minus control {issue-check_i:+,}). Redemptions give {redemption:,} versus {check_r:,} '
                  f'({redemption-check_r:+,}). Subtracting reconstructed redemptions from reconstructed issues gives {net:+,}. '
                  'Gross debt includes government-account transactions and valuation adjustments such as discounts or accrued principal that do not generate the same TGA cash movement. '
                  'The components and cash controls are independently rounded in millions, so small differences can occur.')


def refunds(p):
    eft = p.cells(['II_BUS_EFT', 'II_IND_EFT', 'V_BUS_EFT', 'V_IND_EFT'])
    check = p.cells(['V_BUS_CHECK', 'V_IND_CHECK'])
    assert all(eft[i]['value'] == eft[i+2]['value'] for i in (0,1))
    eft_total = eft[2]['value'] + eft[3]['value']
    check_total = sum(item['value'] for item in check)
    return answer({'eft': eft_total, 'checks': check_total, 'issued': eft_total+check_total},
                  eft + check + [p.note('BASIS')],
                  f'On {p.date} the business and individual EFT amounts in Table II withdrawals are the same refunds reported as EFT in Table V. '
                  f'Count the {eft_total:,} million once and add {check_total:,} million in checks issued in Table V for {eft_total+check_total:,} million issued. '
                  'Issuance does not prove that an individual check cleared that day. The statement records cash withdrawals when processed.')


def ceiling(p):
    # Reconstruct from the printed outstanding aggregate. Public and intragovernmental holdings are its components, not extra terms.
    component_names = ['C_OUT', 'C_OTHER', 'C_DISC', 'C_FFB', 'C_GUAR']
    out, other, discount, ffb, guarantee = [p.value(s, 'close') for s in component_names]
    bridge = out - other - discount - ffb + guarantee
    reported = p.value('C_SUBJECT', 'close')
    movement = reported - p.value('C_SUBJECT', 'open')
    limit = p.value('C_LIMIT', 'close')
    if limit == 'SUSP-1':
        headroom = None
        description = ('The closing statutory ceiling was suspended. A finite arithmetic headroom is undefined during the suspension, '
                       'and the statement does not establish the amount Treasury could finance.')
    else:
        assert isinstance(limit, int)
        headroom = limit - reported
        description = (f'The closing statutory ceiling was in force at {limit:,} million. Relative to reported closing exposure, '
                       f'arithmetic headroom was {headroom:,} million. This rounded statutory difference alone does not establish practical financing capacity.')
    evidence = p.cells(component_names, 'close') + [p.cell('C_SUBJECT', 'close'), p.cell('C_SUBJECT', 'open'),
                                                    p.cell('C_LIMIT', 'close'), p.note('NOTE_CEILING'), p.note('ROUND')]
    return answer({'subject_bridge': bridge, 'exposure_change': movement, 'headroom': headroom}, evidence,
                  f'For {p.date} outstanding less other debt, unamortized discount and Federal Financing Bank debt, plus guaranteed debt, gives '
                  f'{bridge:,} million, a difference of {bridge-reported:+,} from the reported closing exposure of {reported:,}. '
                  f'The reported closing balance minus the reported opening balance gives a daily change of {movement:+,} million. {description}')


def customs(p, gross_claim):
    today, mtd = p.value('II_CUSTOMS'), p.value('II_CUSTOMS', 'mtd')
    verdict = ('The gross-deposits claim is supported.' if gross_claim else 'The exact daily net tariff revenue claim is unsupported.')
    return answer({'gross_today': today, 'gross_mtd': mtd}, [p.cell('II_CUSTOMS'), p.cell('II_CUSTOMS', 'mtd')],
                  f'{verdict} On {p.date}, Table II reports gross deposits of customs and certain excise taxes of {today:,} million today and '
                  f'{mtd:,} million month to date. To establish exact daily net tariff revenue, isolate the customs-duty receipts from excise and '
                  'match the relevant refunds, rebates and drawbacks to the same reporting period. The agency withdrawal row does not identify those offsets.')


def copy_only(p):
    # Direct same-field or nearest named control total. No arithmetic, semantic interpretation, rankings or generated citations.
    mapping = {1: {}, 2: {'gross_issues': ('BI_GROSS', 'today'), 'issue_cash': ('II_ISS', 'today'),
                          'redemption_cash': ('II_RED', 'today')}, 3: {}, 4: {'subject_bridge': ('C_SUBJECT', 'close')},
               5: {'gross_today': ('II_CUSTOMS','today'), 'gross_mtd': ('II_CUSTOMS','mtd')}}[p.task]
    evidence = [p.cell(*rc) for rc in mapping.values()]
    printed = [p.rows[e['row']]['label'] + f" [{e['column']}] {e['value']:,}" for e in evidence]
    return answer({key: p.value(*rc) for key,rc in mapping.items()}, evidence, '. '.join(printed))


def generate(packet_root, out, gross_dev):
    calculated, copied, hashes = {}, {}, {}
    for index, date in enumerate((*DEV, 'MASKED-DAY'), start=1):
        for task in ((4,) if index == 3 else range(1,6)):
            source = packet_root / date / f'task-{task}.json'
            raw = source.read_bytes()
            p = Packet(json.loads(raw))
            assert p.date == date and p.task == task and p.synthetic == (index == 3)
            assert len({row['id'] for row in json.loads(raw)['rows']}) == len(json.loads(raw)['rows'])
            key = 'diagnostic-t4' if index == 3 else f'dev{index}-t{task}'
            if task == 5:
                result = customs(p, gross_claim=(index == gross_dev))
            else:
                result = {1: cash, 2: debt, 3: refunds, 4: ceiling}[task](p)
            calculated[key] = result
            copied[key] = copy_only(p)
            hashes[key] = hashlib.sha256(raw).hexdigest()
    assert len(calculated) == len(copied) == len(hashes) == 11
    out.mkdir(parents=True, exist_ok=True)
    for name, entries in [('arithmetic', calculated), ('copy', copied), ('packet-sha256', hashes)]:
        target = out / f'{name}.json'
        target.write_text(json.dumps(entries, indent=2, ensure_ascii=False)+'\n')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--packets', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    cli.add_argument('--gross-dev', type=int, choices=[1,2], required=True,
                     help='index with the supported gross-deposits prompt; the other date has the unsupported net claim')
    args = cli.parse_args()
    generate(args.packets, args.out, args.gross_dev)
