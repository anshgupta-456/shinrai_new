// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_r = 60;  // entity r
height_r = 40;
x_r = 0;
y_r = 0;

// holes
hole_d_h = 8;  // hole h
hcx_h = 30;
hcy_h = 20;

difference() {
  translate([x_r, y_r, 0]) square([width_r, height_r], center=false);
  translate([hcx_h, hcy_h, 0]) circle(d=hole_d_h);
}
