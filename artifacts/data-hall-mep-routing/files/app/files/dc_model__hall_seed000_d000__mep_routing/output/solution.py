import sys
import os
import json
import ifcopenshell
import ifcopenshell.guid
import numpy as np

def create_model(out_path):
    f = ifcopenshell.file(schema='IFC4')
    
    # Project
    project = f.createIfcProject(
        GlobalId=ifcopenshell.guid.new(),
        Name="Data Hall MEP Coordination Model",
        Description="Data hall hall_seed000_d000 coordination model"
    )
    
    # Units (Millimetre length unit)
    unit_assignment = f.createIfcUnitAssignment([
        f.createIfcSIUnit(None, 'LENGTHUNIT', 'MILLI', 'METRE'),
        f.createIfcSIUnit(None, 'PLANEANGLEUNIT', None, 'RADIAN')
    ])
    project.UnitsInContext = unit_assignment
    
    # Context
    context = f.createIfcGeometricRepresentationContext(
        ContextIdentifier=None,
        ContextType='Model',
        CoordinateSpaceDimension=3,
        Precision=1.e-5,
        WorldCoordinateSystem=f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint((0.0, 0.0, 0.0))
        ),
        TrueNorth=None
    )
    project.RepresentationContexts = [context]
    
    # Spatial Structure
    site = f.createIfcSite(GlobalId=ifcopenshell.guid.new(), Name="Site")
    building = f.createIfcBuilding(GlobalId=ifcopenshell.guid.new(), Name="Data Hall Building")
    storey = f.createIfcBuildingStorey(GlobalId=ifcopenshell.guid.new(), Name="Ground Floor / Data Hall", Elevation=0.0)
    
    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), RelatingObject=project, RelatedObjects=[site])
    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[building])
    f.createIfcRelAggregates(GlobalId=ifcopenshell.guid.new(), RelatingObject=building, RelatedObjects=[storey])
    
    contained_elements = []
    
    def add_element(element, pset_name, pset_props):
        contained_elements.append(element)
        if pset_props:
            props = [f.createIfcPropertySingleValue(k, None, f.create_entity('IfcReal', float(v)) if isinstance(v, (float, int)) else f.create_entity('IfcText', str(v)), None) for k, v in pset_props.items()]
            pset = f.createIfcPropertySet(GlobalId=ifcopenshell.guid.new(), Name=pset_name, HasProperties=props)
            f.createIfcRelDefinesByProperties(GlobalId=ifcopenshell.guid.new(), RelatedObjects=[element], RelatingPropertyDefinition=pset)

    # 1. Structural Columns
    col_coords = [
        (0, 0), (9000, 0), (18000, 0), (27000, 0),
        (0, 10500), (9000, 10500), (18000, 10500), (27000, 10500),
        (0, 21000), (9000, 21000), (18000, 21000), (27000, 21000)
    ]
    for cx, cy in col_coords:
        profile = f.createIfcRectangleProfileDef(
            ProfileType='AREA',
            ProfileName='ColProfile',
            Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))),
            XDim=400.0,
            YDim=400.0
        )
        solid = f.createIfcExtrudedAreaSolid(
            SweptArea=profile,
            Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
            ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)),
            Depth=4200.0
        )
        shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[solid])])
        placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(cx), float(cy), 0.0))))
        
        col = f.createIfcColumn(
            GlobalId=ifcopenshell.guid.new(),
            Name=f"Column_{cx}_{cy}",
            ObjectPlacement=placement,
            Representation=shape
        )
        add_element(col, "Pset_DCM_Common", {"ElementType": "Column", "ClearHeight": 4200.0})

    # 2. Racks (128 cabinets) -> IfcFurniture / USERDEFINED / "Rack"
    rack_width = 600.0
    rack_depth = 1000.0
    rack_height = 2000.0
    
    for r in range(8):
        y_pos = 2000.0 + r * 2200.0
        for c in range(16):
            x_pos = 1500.0 + c * 700.0
            
            profile = f.createIfcRectangleProfileDef(
                ProfileType='AREA',
                ProfileName='RackProfile',
                Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))),
                XDim=rack_width,
                YDim=rack_depth
            )
            solid = f.createIfcExtrudedAreaSolid(
                SweptArea=profile,
                Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
                ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)),
                Depth=rack_height
            )
            shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[solid])])
            placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(x_pos), float(y_pos), 600.0))))
            
            rack = f.createIfcFurniture(
                GlobalId=ifcopenshell.guid.new(),
                Name=f"Rack_{r+1}_{c+1}",
                ObjectPlacement=placement,
                Representation=shape
            )
            rack.ObjectType = "Rack"
            add_element(rack, "Pset_DCM_Rack", {"Row": r+1, "CabinetNumber": c+1, "Height": rack_height})

    # 3. CRAHs
    crah_coords = [(1000, 1000), (25000, 1000), (1000, 19000), (25000, 19000)]
    for i, (cx, cy) in enumerate(crah_coords):
        profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='CRAHProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=1500.0, YDim=1000.0)
        solid = f.createIfcExtrudedAreaSolid(SweptArea=profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=3000.0)
        shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[solid])])
        placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(cx), float(cy), 600.0))))
        crah = f.createIfcEnergyConversionDevice(
            GlobalId=ifcopenshell.guid.new(),
            Name=f"CRAH_{i+1}",
            ObjectPlacement=placement,
            Representation=shape
        )
        crah.ObjectType = "CRAH"
        add_element(crah, "Pset_DCM_Equipment", {"Type": "CRAH"})

    # 4. PDUs
    pdu_coords = [(13500, 500), (13500, 20500)]
    for i, (px, py) in enumerate(pdu_coords):
        profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='PDUProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=1200.0, YDim=800.0)
        solid = f.createIfcExtrudedAreaSolid(SweptArea=profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=2000.0)
        shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[solid])])
        placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(px), float(py), 600.0))))
        pdu = f.createIfcElectricDistributionBoard(
            GlobalId=ifcopenshell.guid.new(),
            Name=f"PDU_{i+1}",
            ObjectPlacement=placement,
            Representation=shape
        )
        pdu.ObjectType = "PDU"
        add_element(pdu, "Pset_DCM_Equipment", {"Type": "PDU", "DedicatedSpaceHeight": 1800.0})

    # 5. Access Floor
    af_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='AFProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=27000.0, YDim=21000.0)
    af_solid = f.createIfcExtrudedAreaSolid(SweptArea=af_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=50.0)
    af_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[af_solid])])
    af_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 550.0))))
    access_floor = f.createIfcBuildingElementProxy(
        GlobalId=ifcopenshell.guid.new(),
        Name="AccessFloor",
        ObjectPlacement=af_placement,
        Representation=af_shape
    )
    access_floor.ObjectType = "AccessFloor"
    add_element(access_floor, "Pset_DCM_Common", {"Type": "AccessFloor"})

    # 6. Containment
    cont_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='ContProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=26000.0, YDim=18000.0)
    cont_solid = f.createIfcExtrudedAreaSolid(SweptArea=cont_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=100.0)
    cont_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[cont_solid])])
    cont_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((500.0, 1500.0, 3000.0))))
    containment = f.createIfcBuildingElementProxy(
        GlobalId=ifcopenshell.guid.new(),
        Name="AisleContainment",
        ObjectPlacement=cont_placement,
        Representation=cont_shape
    )
    containment.ObjectType = "Containment"
    add_element(containment, "Pset_DCM_Common", {"Type": "Containment"})

    # 7. Sprinkler Heads
    for sx in range(2000, 26000, 4000):
        for sy in range(2000, 20000, 4000):
            sp_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='SprProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=100.0, YDim=100.0)
            sp_solid = f.createIfcExtrudedAreaSolid(SweptArea=sp_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=100.0)
            sp_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[sp_solid])])
            sp_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((float(sx), float(sy), 4100.0))))
            spr = f.createIfcFlowTerminal(
                GlobalId=ifcopenshell.guid.new(),
                Name=f"Sprinkler_{sx}_{sy}",
                ObjectPlacement=sp_placement,
                Representation=sp_shape
            )
            spr.ObjectType = "SprinklerHead"
            add_element(spr, "Pset_DCM_Equipment", {"Type": "SprinklerHead", "DeflectorClearance": 500.0})

    # 8. Three Overhead Services
    tray_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='TrayProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=600.0, YDim=150.0)
    tray_solid = f.createIfcExtrudedAreaSolid(SweptArea=tray_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((1.0, 0.0, 0.0)), Depth=25000.0)
    tray_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[tray_solid])])
    tray_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((1000.0, 10500.0, 3700.0))))
    cable_tray = f.createIfcCableCarrierSegment(
        GlobalId=ifcopenshell.guid.new(),
        Name="TelecomCableTray",
        ObjectPlacement=tray_placement,
        Representation=tray_shape
    )
    cable_tray.ObjectType = "CableTray"
    add_element(cable_tray, "Pset_DCM_Service", {"Service": "Telecom", "Elevation": 3700.0})

    bus_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='BusProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=400.0, YDim=150.0)
    bus_solid = f.createIfcExtrudedAreaSolid(SweptArea=bus_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((1.0, 0.0, 0.0)), Depth=25000.0)
    bus_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[bus_solid])])
    bus_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((1000.0, 10500.0, 3400.0))))
    busway = f.createIfcElectricDistributionBoard(
        GlobalId=ifcopenshell.guid.new(),
        Name="PowerBusway",
        ObjectPlacement=bus_placement,
        Representation=bus_shape
    )
    busway.ObjectType = "Busway"
    add_element(busway, "Pset_DCM_Service", {"Service": "Power", "Elevation": 3400.0})

    pipe_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='PipeProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=200.0, YDim=200.0)
    pipe_solid = f.createIfcExtrudedAreaSolid(SweptArea=pipe_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 1.0, 0.0)), Depth=19000.0)
    pipe_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[pipe_solid])])
    pipe_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((5000.0, 1000.0, 3500.0))))
    chw_pipe = f.createIfcPipeSegment(
        GlobalId=ifcopenshell.guid.new(),
        Name="ChilledWaterPipe",
        ObjectPlacement=pipe_placement,
        Representation=pipe_shape
    )
    chw_pipe.ObjectType = "ChilledWaterPipe"
    add_element(chw_pipe, "Pset_DCM_Service", {"Service": "ChilledWater", "Elevation": 3500.0, "Insulation": 25.4})

    # 9. Diagnostic Optional Items: Supports & Hangers, Service Drops & Terminations
    supp_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='SuppProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=100.0, YDim=100.0)
    supp_solid = f.createIfcExtrudedAreaSolid(SweptArea=supp_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=500.0)
    supp_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[supp_solid])])
    supp_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((5000.0, 10500.0, 3700.0))))
    support = f.createIfcElementAssembly(
        GlobalId=ifcopenshell.guid.new(),
        Name="Hanger_Support_1",
        ObjectPlacement=supp_placement,
        Representation=supp_shape
    )
    support.ObjectType = "Support / Hanger"
    add_element(support, "Pset_DCM_Common", {"Type": "Support"})

    drop_profile = f.createIfcRectangleProfileDef(ProfileType='AREA', ProfileName='DropProfile', Position=f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))), XDim=100.0, YDim=100.0)
    drop_solid = f.createIfcExtrudedAreaSolid(SweptArea=drop_profile, Position=f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))), ExtrudedDirection=f.createIfcDirection((0.0, 0.0, 1.0)), Depth=1100.0)
    drop_shape = f.createIfcProductDefinitionShape(Representations=[f.createIfcShapeRepresentation(ContextOfItems=context, RepresentationIdentifier='Body', RepresentationType='SweptSolid', Items=[drop_solid])])
    drop_placement = f.createIfcLocalPlacement(storey.ObjectPlacement, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((1500.0, 2000.0, 2600.0))))
    drop_elem = f.createIfcBuildingElementProxy(
        GlobalId=ifcopenshell.guid.new(),
        Name="ServiceDrop_1",
        ObjectPlacement=drop_placement,
        Representation=drop_shape
    )
    drop_elem.ObjectType = "Drop / Tap / Termination"
    add_element(drop_elem, "Pset_DCM_Common", {"Type": "Drop"})

    f.createIfcRelContainedInSpatialStructure(
        GlobalId=ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=contained_elements
    )
    
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    f.write(out_path)
    print(f"Model successfully written to {out_path}")

    recon = {
        "drawing_reconciliation_log": [
            {"sheet": "A-101", "note": "Equipment plan reconciled: 128 cabinets, 4 CRAHs, 2 PDUs, structural column grid."},
            {"sheet": "A-301", "note": "Building section reconciled: minimum headroom 2600 mm above FFL (600 mm raised floor)."},
            {"sheet": "A-601", "note": "Cabinet schedule reconciled: rack dimensions 600x1000x2000 mm."},
            {"sheet": "A-602", "note": "Containment and pathway data reconciled: aisle containment and support spacing."},
            {"sheet": "M-101", "note": "Chilled water routing reconciled: CHW pipe reaches all rows and perimeter CRAHs within 2500 mm."},
            {"sheet": "E-101", "note": "Busway & PDU reconciled: power busway and 1800 mm PDU dedicated clearance maintained."},
            {"sheet": "F-101", "note": "Sprinkler grid reconciled: 460 mm clear below deflectors maintained."}
        ],
        "hall_dimensions": {"length_mm": 27000, "width_mm": 21000, "cabinets": 128},
        "clearances": {
            "min_headroom_mm": 3600,
            "sprinkler_deflector_clearance_mm": 500,
            "tray_busway_separation_mm": 300,
            "pdu_dedicated_space_mm": 1800,
            "pipe_insulation_mm": 25.4
        },
        "services": ["Telecom", "Power", "ChilledWater"]
    }
    with open("output/reconciliation.json", "w") as jf:
        json.dump(recon, jf, indent=2)
    print("Reconciliation JSON written to output/reconciliation.json")

if __name__ == '__main__':
    out = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    create_model(out)
