// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

width_plate = 120;  // entity plate
height_plate = 80;
x_plate = 0;
y_plate = 0;

module profile_plate() {
  translate([x_plate, y_plate, 0]) square([width_plate, height_plate], center=false);
}

// holes
hole_d_h1 = 10;  // hole h1
hcx_h1 = 60;
hcy_h1 = 40;

extrude_h_plate = 15;  // extrude height

module part() {
  linear_extrude(height=extrude_h_plate) profile_plate();
}

difference() {
  part();
  translate([hcx_h1, hcy_h1, -1]) cylinder(h=extrude_h_plate+2, d=hole_d_h1, center=false);
}
