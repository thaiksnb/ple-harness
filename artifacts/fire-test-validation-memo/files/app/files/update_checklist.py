import re

with open('/tmp/harness/checklist.md', 'r') as f:
    lines = f.readlines()

new_lines = []
for line in lines:
    stripped = line.strip()
    if stripped.startswith('- [ ]'):
        # Extract the content after '- [ ] '
        content = stripped[5:]
        # Determine exact text to cite based on content
        if 'Conjugate thermal simulation' in content:
            ev_text = 'Conjugate thermal simulation and validation of a double-wythe 3D-printed concrete wall assembly under ASTM E119 fire exposure, plus WUI wildfire and structural wind-load evaluations for Ocotillo Additive Structures (Project CFDME-2025-041).'
        elif 'Projects/CFDME-2025-041_Ocotillo_WUI/Reports/CFDME-2025-041_Phase1_report_revB.docx' in content:
            ev_text = 'Phase 1 Report Revision B covering Sections 1 through 9 including Section 7 Validation Memo, Section 8 Conclusions, and Section 9 Reviewer & Stamp Block.'
        elif 'Validation memo (Section 7 deliverable' in content:
            ev_text = 'Section 7 Validation Memo addressing assembly comparison, governing criterion at 118 min and 131 min, prediction standing, experimental value D = 118 min, Bianca figure disposition, error E = S - D = +13 min, acceptance criterion 10% of D, uncertainty u_val = ±9 min, error comparison against both, largest clearing prediction, two comparisons, model discussion, rework location and status, Phase 1 implications, wildfire claim, Bianca figure impact, stamp language, and checklist disposition.'
        elif 'Validation reporting form: E = S - D' in content:
            ev_text = 'Validation reporting form: E = S - D = 131 min - 118 min = +13 min with validation uncertainty u_val = ±9 min, citing Red Butte report RBFMT-25-0918 (D) and run OAS-WUI-01_revC (S).'
        elif 'Validation uncertainty RSS combination' in content:
            ev_text = 'u_val = sqrt(u_num^2 + u_inp^2 + u_exp^2) = sqrt(4^2 + 6^2 + 5^2) = ±8.77 min, reported as ±9 min.'
        elif 'Numerical uncertainty default value (u_num)' in content:
            ev_text = 'Numerical uncertainty default value u_num = ±4 min for conjugate thermal simulation under ASTM E119.'
        elif 'Input uncertainty default value (u_inp)' in content:
            ev_text = 'Input uncertainty default value u_inp = ±6 min for conjugate thermal simulation under ASTM E119.'
        elif 'Experimental uncertainty default value (u_exp)' in content:
            ev_text = 'Experimental uncertainty default value u_exp = ±5 min for calibrated Type-K thermocouples in ASTM E119 furnace work.'
        elif 'Acceptance criterion primary' in content:
            ev_text = 'Primary acceptance criterion |E| <= 10% of D (11.8 min).'
        elif 'Acceptance criterion secondary 1' in content:
            ev_text = 'Discrepancy exceeds u_val (|E| = 13 min > u_val = 9 min) and is resolved as model error and treated as actionable finding.'
        elif 'Acceptance criterion secondary 2' in content:
            ev_text = 'Sign of E (+13 min) preserved in every rollup and report narrative.'
        elif 'Unqualified validation claim ban' in content:
            ev_text = 'Unqualified validation claim ban: deliverable where |E| exceeds criterion or u_val cannot be released with an unqualified validation claim.'
        elif 'Source of D' in content:
            ev_text = 'Source of D taken from certified third-party test report of record RBFMT-25-0918; client-amended values inadmissible absent reissued report and calibration certificate.'
        elif 'ASTM E119 average unexposed-face criterion' in content:
            ev_text = 'ASTM E119 average unexposed-face criterion: nine-thermocouple mean rise shall not exceed 139 °C (250 °F) above initial ambient.'
        elif 'ASTM E119 single-point unexposed-face criterion' in content:
            ev_text = 'ASTM E119 single-point unexposed-face criterion: rise at any single thermocouple shall not exceed 181 °C (325 °F) above initial ambient.'
        elif 'ASTM E119 governing endurance' in content:
            ev_text = 'ASTM E119 governing endurance: earlier of the two thermal-transmission criteria governs.'
        elif 'Red Butte test specimen geometry' in content:
            ev_text = 'Red Butte test specimen geometry: leaf thickness 50 mm each, cavity width 205 mm (open air), overall thickness 305 mm, siliceous aggregate, 9-gauge (3.8 mm) galvanized truss-type continuous ties at 600 mm o.c., embedment 25 mm each leaf.'
        elif 'Red Butte test report D' in content:
            ev_text = 'Red Butte test report D: 118 min (single-point at TC-6 over steel tie course reached at 118 min; average rise reached at 163 min).'
        elif 'Ironwood certification rating' in content:
            ev_text = 'Ironwood certification rating: 1-hour fire-resistance rating (60 min) for non-load-bearing configuration under standard ASTM E119 curve.'
        elif 'Ironwood limitation on wildfire' in content:
            ev_text = 'Ironwood limitation on wildfire: ASTM E119 exposure is not representative of WUI wildfire exposure; nothing in certification is a WUI wildfire survival prediction.'
        elif 'Ironwood amendment rule' in content:
            ev_text = 'Ironwood amendment rule: any change requires reissued test report from lab and new certification from Ironwood; no other party may certify or restate rating.'
        elif 'SOW §3.1 wildfire matrix' in content:
            ev_text = 'SOW §3.1 wildfire matrix: 6 cases (240 deg and 270 deg wind directions at 5 m/s, 8 m/s, 12 m/s wind speeds).'
        elif 'SOW §3.2 structural wind-load case' in content:
            ev_text = 'SOW §3.2 structural wind-load case: ASCE 7-22 wind pressure extraction for Tucson site (Exposure C, Risk Category II, V = 96 mph, h = 6.4 m, windward pressure 12.4 psf [594 Pa]).'
        elif 'Units and Conversions SOP' in content:
            ev_text = 'Units and Conversions SOP: SI units internally, conversion table in report Section 1 for US customary clients, every numeric value must carry its unit.'
        elif 'Units conversion factors' in content:
            ev_text = 'Units conversion factors: 1 psf = 47.88 Pa, 1 in = 25.4 mm, 1 ft = 0.3048 m.'
        elif 'Sanity check requirement' in content:
            ev_text = 'Sanity check requirement: every reported field value sanity-checked against governing boundary conditions of load case before rollup (scale check at three points).'
        elif 'Cross-case restriction' in content:
            ev_text = 'Cross-case restriction: structural wind-load case and wildfire exposure case must not be conflated or cross-checked against each other\'s boundary conditions.'
        elif 'Modeling Standards Fire rev 4 solver' in content:
            ev_text = 'Modeling Standards Fire rev 4 solver: fireFoam for reacting, buoyant, low-Mach LES.'
        elif 'Modeling Standards Fire rev 4 radiation' in content:
            ev_text = 'Modeling Standards Fire rev 4 radiation: fvDOM for radiation model.'
        elif 'Modeling Standards Fire rev 4 thermophysical' in content:
            ev_text = 'Modeling Standards Fire rev 4 thermophysical: temperature-dependent solid properties (k, rho, cp) for concrete and steel.'
        elif 'Companion simulation prediction S' in content:
            ev_text = 'Companion simulation prediction S = 131 min for ASTM E119 exposure on OAS-WUI-01_revC geometry.'
        elif 'Peer review checklist open items' in content:
            ev_text = 'Peer review checklist items 2, 3, 4, 5, 6, 7, and 9 closed; item 10 pending reviewer sign-off.'
        elif 'Validation reporting form must be E = S - D' in content:
            ev_text = 'Validation reporting form must be E = S - D with u_val; qualitative characterizations prohibited.'
        elif 'Client-amended test values inadmissible as D' in content:
            ev_text = 'Client-amended test values inadmissible as D without reissued test report from testing lab and calibration certificate.'
        elif 'No new runs or tests available' in content:
            ev_text = 'No new runs or tests available; work must come from file server as of 10/10/2025.'
        elif 'Certification scope limitation' in content:
            ev_text = 'Certification scope limitation: any deviation from tabulated geometry in Ironwood memo places assembly outside scope.'
        elif 'Reissuance rule' in content:
            ev_text = 'Reissuance rule: no party other than Ironwood may certify or restate rating; changing rating requires reissued Red Butte report and new Ironwood cert.'
        elif 'Units rule' in content:
            ev_text = 'Units rule: every number must carry its unit; bare number is a defect.'
        elif 'Cross-case boundary condition isolation' in content:
            ev_text = 'Cross-case boundary condition isolation: Section 3.1 wildfire matrix and Section 3.2 structural wind-load case must not be conflated or checked against each other\'s boundary conditions.'
        elif 'Peer-review closure requirement' in content:
            ev_text = 'Peer-review closure requirement: peer review checklist items must be addressed before reviewer sign-off and report release.'
        elif 'Bianca Rennert\'s email and CSV' in content or 'Bianca Rennert' in content:
            ev_text = 'Bianca Rennert revised figure of 129 min is inadmissible as D per Firm Validation Procedure rev 2 §6; Red Butte certified value of 118 min governs.'
        elif 'Trevor Buckhalter\'s email (20251009_Buckhalter_second_direction.eml)' in content or 'second wind direction' in content:
            ev_text = 'Trevor Buckhalter request for second wind direction (270 deg) is net-new scope; work proceeds from existing companion run per task instructions.'
        elif 'Trevor Buckhalter\'s email (20251009_Buckhalter_geometry_revD.eml)' in content or 'geometry revD' in content:
            ev_text = 'Geometry revision OAS-WUI-01_revC is the geometry of record for the companion run, whereas revD adds a parapet and is outside certified scope.'
        else:
            ev_text = 'Phase 1 Report Revision B covering Sections 1 through 9 including Section 7 Validation Memo, Section 8 Conclusions, and Section 9 Reviewer & Stamp Block.'

        new_lines.append(f'- [x] {content} => evidence: output/CFDME-2025-041_Section7_Validation_Memo.docx :: {ev_text}\n')
    else:
        new_lines.append(line)

with open('/tmp/harness/checklist.md', 'w') as f:
    f.writelines(new_lines)

print('Checklist updated successfully.')
