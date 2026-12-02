"""Built-in synthetic wet-lab demo datasets for `labqc demo` (zero real patient/lab data)."""

from __future__ import annotations

from typing import Dict

DEMO_ALL_CSV = """sample_id,gene_symbol,batch,treatment,concentration,ct_value,viability_pct,notes
S001,TP53,Plate_1,Vehicle,12.5 ng/mL,22.1,96.4,ok
S002,BRCA1,Plate_1,Vehicle,15.0 ng/mL,22.4,95.1,ok
S003,1-Mar,Plate_1,Vehicle,18.2 ng/mL,21.9,97.0,excel_converted
S004,2-Sep,Plate_1,AntiPD1,0.025 ug/mL,22.3,94.8,mixed_unit
S005,EGFR,Plate_1,AntiPD1,24.0 ng/mL,22.5,93.2,ok
S006,1-Dec,Plate_1,AntiPD1,19.4 ng/mL,22.0,95.9,excel_converted
S007,2.31E+13,Plate_1,Vehicle,21.0 ng/mL,22.2,92.5,sci_id
S008,PDCD1,Plate_1,AntiPD1,22.8 ng/mL,22.6,96.1,ok
S009,MYC,Plate_2,Vehicle,112.0 ng/mL,26.8,78.4,batch_shift
S010,CD8A,Plate_2,Vehicle,108.5 ng/mL,27.1,76.9,batch_shift
S011,4-Oct,Plate_2,AntiPD1,115.0 ng/mL,26.9,79.2,excel_converted
S012,GAPDH,Plate_2,AntiPD1,0.120 ug/mL,27.0,77.5,mixed_unit
S013,ACTB,Plate_2,Vehicle,118.4 ng/mL,27.3,80.1,batch_shift
S014,FOXP3,Plate_2,AntiPD1,121.0 ng/mL,26.7,340.0,outlier_pct
S014,FOXP3,Plate_2,AntiPD1,121.0 ng/mL,26.7,#DIV/0!,dup_and_excel_err
S016,IFNG,Plate_2,AntiPD1,NA,Undetermined,81.2,missing_and_undet
S017,GZMB,Plate_2,AntiPD1,119.5 ng/mL,27.2,79.8,batch_shift
NTC_1,NTC_Water,Plate_2,NTC,0 ng/mL,31.4,0.0,ntc_contamination
"""

DEMO_QPCR_CSV = """sample_id,target,role,ct
Sample_A,GAPDH,Sample,18.42
Sample_A,GAPDH,Sample,18.49
Sample_A,IL6,Sample,24.10
Sample_A,IL6,Sample,25.35
Sample_B,GAPDH,Sample,18.55
Sample_B,GAPDH,Sample,18.61
Sample_B,IL6,Sample,27.20
Sample_B,IL6,Sample,Undetermined
NTC_1,IL6,NTC,32.10
Sample_C,IL6,Sample,45.20
"""

DEMO_CURVE_CSV = """well,role,std_conc,od450
A1,Standard,0,0.042
A2,Standard,10,0.185
A3,Standard,25,0.412
A4,Standard,50,0.790
A5,Standard,100,1.420
A6,Standard,200,1.310
B1,Unknown,,0.520
B2,Unknown,,1.890
B3,Unknown,,-0.015
"""

DEMO_SCENARIOS: Dict[str, str] = {
    "all": DEMO_ALL_CSV,
    "qpcr": DEMO_QPCR_CSV,
    "curve": DEMO_CURVE_CSV,
}
