"""§11.7 model.step — AP242 B-rep. The slot was empty for want of a kernel."""
from __future__ import annotations

from drawing_pipeline.cad import call

PKG = {"material": "SPHC", "thickness_mm": 3.2}
IR = {
    "features": (
        {"id": "o1", "feature_type": "outline",
         "params": {"width_mm": 306.0, "height_mm": 50.0, "thickness_mm": 3.2}},
        {"id": "h1", "feature_type": "hole_pattern",
         "params": {"count": 3, "pitch_mm": 143.0, "offset_x_mm": 10.0,
                    "offset_y_mm": 25.0, "diameter_mm": 12.0}},
    ),
    "dimensions": (), "relationships": (), "constraints": (),
}


def _tree():
    return call("cad.build", IR, package=PKG)["tree"]


def test_it_writes_a_real_step_file(tmp_path):
    path = tmp_path / "model.step"
    out = call("cad.model_step", cad=_tree(), path=path)
    assert out["ok"] is True
    assert out["schema"] == "AP242"
    assert path.exists() and path.stat().st_size > 1000
    assert path.read_text(errors="replace").startswith("ISO-10303-21;")


def test_the_written_solid_reimports_with_the_same_volume(tmp_path):
    """A file that writes but does not read back is not a deliverable."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader

    path = tmp_path / "model.step"
    call("cad.model_step", cad=_tree(), path=path)
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.TransferRoots()
    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(reader.OneShape(), props)
    built = _tree()["solids"][0]["volume"]
    assert abs(props.Mass() - built) < 1e-6


def test_no_solid_is_an_empty_result_not_a_zero_byte_file(tmp_path):
    path = tmp_path / "model.step"
    assert call("cad.model_step", cad={"solids": ()}, path=path) == ()
    assert not path.exists()


def test_a_solid_without_a_path_still_emits_ap242_text():
    out = call("cad.model_step", cad=_tree())
    assert out["ok"] is True
    assert out["schema"] == "AP242"
    assert (out.get("step") or "").startswith("ISO-10303-21;")
