// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_w = 200;  // entity w
height_w = 20;
x_w = 5;
y_w = 5;

module profile_w() {
  translate([x_w, y_w, 0]) square([width_w, height_w], center=false);
}

extrude_h_w = 3;  // extrude height

module part() {
  linear_extrude(height=extrude_h_w) profile_w();
}

part();
