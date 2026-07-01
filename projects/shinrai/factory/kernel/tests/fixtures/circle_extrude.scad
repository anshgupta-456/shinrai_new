// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

diameter_c1 = 40;  // entity c1
cx_c1 = 0;
cy_c1 = 0;

module profile_c1() {
  translate([cx_c1, cy_c1, 0]) circle(d=diameter_c1);
}

extrude_h_c1 = 10;  // extrude height

module part() {
  linear_extrude(height=extrude_h_c1) profile_c1();
}

part();
