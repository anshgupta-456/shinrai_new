// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_b = 30;  // entity b
height_b = 30;
x_b = 0;
y_b = 0;

module profile_b() {
  translate([x_b, y_b, 0]) square([width_b, height_b], center=false);
}

extrude_h_b = 60;  // extrude height

module part() {
  linear_extrude(height=extrude_h_b) profile_b();
}

part();
