// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_p = 100;  // entity p
height_p = 50;
x_p = 0;
y_p = 0;

module profile_p() {
  translate([x_p, y_p, 0]) square([width_p, height_p], center=false);
}

// holes
hole_d_a = 6;  // hole a
hcx_a = 25;
hcy_a = 25;
hole_d_b = 6;  // hole b
hcx_b = 75;
hcy_b = 25;

extrude_h_p = 8;  // extrude height

module part() {
  linear_extrude(height=extrude_h_p) profile_p();
}

difference() {
  part();
  translate([hcx_a, hcy_a, -1]) cylinder(h=extrude_h_p+2, d=hole_d_a, center=false);
  translate([hcx_b, hcy_b, -1]) cylinder(h=extrude_h_p+2, d=hole_d_b, center=false);
}
