import math
import numpy as np

from selfdrive.rightd.rightd import RightD


class DetectionStub:
  def __init__(self, bbox, has_mask=False, mask=None):
    self.bbox = bbox
    self.has_mask = has_mask
    self.mask = mask
    self.score = 0.9
    self.cls_id = 2


def make_rd():
  rd = RightD.__new__(RightD)
  rd.width = 128
  rd.height = 64
  rd.K = np.array([[60.0, 0.0, 64.0], [0.0, 60.0, 32.0], [0.0, 0.0, 1.0]], dtype=np.float32)
  rd.R_cam_to_road = np.eye(3, dtype=np.float32)
  rd.t_cam_to_road = np.zeros((3, 1), dtype=np.float32)
  rd.prev_tracks = {}
  return rd


def test_mask_depth_extraction_right():
  rd = make_rd()
  depth_map = np.ones((rd.height, rd.width), dtype=np.float32) * 12.0
  mask = np.zeros((rd.height, rd.width), dtype=np.bool_)
  mask[5:15, 20:30] = True
  depth_map[mask] = 9.0
  det = DetectionStub([20, 5, 30, 15], has_mask=True, mask=mask)
  objs = RightD._detections_to_objects(rd, [det], depth_map, timestamp=1.0)
  assert len(objs) == 1
  obj = objs[0]
  assert math.isclose(obj.dRel, 9.0, rel_tol=1e-3)
  assert obj.depthSource == obj.depthSource.maskMedian


def test_bbox_depth_fallback_right():
  rd = make_rd()
  depth_map = np.ones((rd.height, rd.width), dtype=np.float32) * 18.0
  det = DetectionStub([20, 5, 30, 15], has_mask=False)
  objs = RightD._detections_to_objects(rd, [det], depth_map, timestamp=1.0)
  assert len(objs) == 1
  obj = objs[0]
  assert math.isclose(obj.dRel, 18.0, rel_tol=1e-3)
  assert obj.depthSource == obj.depthSource.bboxCenter
