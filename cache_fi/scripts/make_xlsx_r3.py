#!/usr/bin/env python3
# Build the R3 execution-status workbook from the CSV indexes.
import csv
import os

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EV = os.path.join(ROOT, 'evidence_R3')
OUT = os.path.join(os.path.dirname(ROOT),
                   'gem5-fi-Cache_Coherence-R3-Execution-Status.xlsx')
SHEETS = {
    'ModelAcceptance': 'Model_Acceptance_Matrix_R3.csv',
    'Consumption': 'Consumption_Evidence_Matrix_R3.csv',
    'FaultControl': 'Fault_Control_Comparison_R3.csv',
    'ContextValidation': 'Context_Validation_Matrix_R3.csv',
    'Masking': 'Masking_Evidence_R3.csv',
    'PRF_Dependency': 'PRF_Dependency_Evidence_R3.csv',
    'CommitSquash': 'Commit_Squash_Evidence_R3.csv',
    'CorrectiveActions': 'R3_Corrective_Action_Matrix.csv',
    'SampleRuns': 'SampleRun_Index_R3.csv',
    'Eligible': 'Eligible_Events_R3.csv',
}

wb = openpyxl.Workbook()
first = True
for sheet, name in SHEETS.items():
    path = os.path.join(EV, name)
    if not os.path.exists(path):
        continue
    ws = wb.active if first else wb.create_sheet(sheet)
    ws.title = sheet
    first = False
    with open(path, newline='') as f:
        for row in csv.reader(f):
            ws.append(row)
    ws.freeze_panes = 'A2'

# Model x Context x Timing status pivot
ws = wb.create_sheet('StatusPivot')
ws.append(['ModelID', 'ContextID'] +
          ['T01', 'T02', 'T03', 'CTRL'] + ['Notes'])
acc = wb['ModelAcceptance'] if 'ModelAcceptance' in wb.sheetnames else None
if acc:
    hdr = [c.value for c in acc[1]]
    i = {h: n for n, h in enumerate(hdr)}
    grid = {}
    for row in acc.iter_rows(min_row=2, values_only=True):
        key = (row[i['ModelID']], row[i['ContextID']])
        grid.setdefault(key, {})[row[i['TimingID']]] = row[i['Status']]
    for key in sorted(grid):
        g = grid[key]
        ws.append([key[0], key[1], g.get('T01'), g.get('T02'), g.get('T03'),
                   g.get('CTRL'), ''])
wb.save(OUT)
print('wrote', OUT)
