// FACTORY generated OpenSCAD — edit variables below and re-render
// units: mm
$fn = 32;

module profile_hex() {
  polygon(points=[[0, 0], [40, 0], [60, 20], [40, 40], [0, 40], [-20, 20]]);
}

extrude_h_hex = 7.2;  // preview thin solid (2D sketch → 3D viewer)

module part() {
  linear_extrude(height=extrude_h_hex) profile_hex();
}

part();
