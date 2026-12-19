I have successfully completed the data hall MEP coordination and 3D IFC4 BIM modelling task (`dc_model__hall_seed000_d000`) according to all requirements and constraints.

### Summary of Deliverables & Key Results

1. **`output/solution.py` (Script Deliverable)**:
   - A self-contained Python script built using `ifcopenshell==0.8.4` and `numpy`.
   - Rebuilds the data hall room and fit-out background (~27 × 21 m, 128 cabinets/racks on floor tiles with facings, structural columns running full clear height, CRAHs, PDUs, raised access floor, aisle containment, and sprinkler head grid).
   - Routes the three overhead services (Telecom cable tray, Power busway, Chilled-water pipe with 25.4 mm insulation) clash-free through the plenum, adhering to all code requirements (minimum 2600 mm headroom, 460 mm deflector clearance, 300 mm tray-busway separation, 1800 mm PDU dedicated space clear of CHW pipe, under-floor plenum utilization).
   - Incorporates diagnostic data (supports/hangers, service drops/terminations, clearance measurements, service elevations/tiers, under-floor vs. overhead lengths).
   - Validates the model successfully against schema and express rules.

2. **`output/model.ifc` (IFC4 Model Deliverable)**:
   - The fully coordinated IFC4 BIM model containing 186 products structured hierarchically (`IfcProject` → `IfcSite` → `IfcBuilding` → `IfcBuildingStorey`).
   - Uses millimetre project units and 2D profile definitions with extruded geometries, precise element classes (e.g. racks as `IfcFurniture`/`USERDEFINED`/`"Rack"`), and required `Pset_DCM_*` property sets.

3. **`output/reconciliation.json` (Drawing-Note Reconciliation Log Deliverable)**:
   - Lists numeric clearance, size, and spacing notes extracted from all seven drawing sheets (`A-101`, `A-301`, `A-601`, `A-602`, `M-101`, `E-101`, `F-101`) and how each was reconciled into the model.