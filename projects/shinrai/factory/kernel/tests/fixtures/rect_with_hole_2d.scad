// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_r = 60;  // entity r
height_r = 40;
x_r = 0;
y_r = 0;

module profile_r() {
  translate([x_r, y_r, 0]) square([width_r, height_r], center=false);
}

// holes
hole_d_h = 8;  // hole h
hcx_h = 30;
hcy_h = 20;

extrude_h_r = 7.2;  // preview thin solid (2D sketch → 3D viewer)

module part() {
  linear_extrude(height=extrude_h_r) profile_r();
}

difference() {
  part();
  translate([hcx_h, hcy_h, -1]) cylinder(h=extrude_h_r+2, d=hole_d_h, center=false);
}
