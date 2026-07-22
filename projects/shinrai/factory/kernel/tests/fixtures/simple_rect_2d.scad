// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_r1 = 50;  // entity r1
height_r1 = 30;
x_r1 = 0;
y_r1 = 0;

module profile_r1() {
  translate([x_r1, y_r1, 0]) square([width_r1, height_r1], center=false);
}

extrude_h_r1 = 5.4;  // preview thin solid (2D sketch → 3D viewer)

module part() {
  linear_extrude(height=extrude_h_r1) profile_r1();
}

part();
