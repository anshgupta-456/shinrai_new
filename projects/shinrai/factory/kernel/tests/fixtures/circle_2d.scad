// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

diameter_c = 20;  // entity c
cx_c = 10;
cy_c = 10;

module profile_c() {
  translate([cx_c, cy_c, 0]) circle(d=diameter_c);
}

extrude_h_c = 3.6;  // preview thin solid (2D sketch → 3D viewer)

module part() {
  linear_extrude(height=extrude_h_c) profile_c();
}

part();
