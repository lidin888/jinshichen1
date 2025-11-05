import math
import types

import numpy as np

from selfdrive.leftd.leftd import LeftD


class DetectionStub:
  def __init__(self, bbox, has_mask=False, mask=None):
    self.bbox = bbox
    self.has_mask = has_mask
    self.mask = mask
    self.score = 0.9
    self.cls_id = 1


def make_ld():
  ld = LeftD.__new__(LeftD)
  ld.width = 128
  ld.height = 64
  ld.K = np.array([[50.0, 0.0, 64.0], [0.0, 50.0, 32.0], [0.0, 0.0, 1.0]], dtype=np.float32)
  ld.R_cam_to_road = np.eye(3, dtype=np.float32)
  ld.t_cam_to_road = np.zeros((3, 1), dtype=np.float32)
  ld.prev_tracks = {}
  return ld


def test_mask_depth_extraction():
  ld = make_ld()
  depth_map = np.ones((ld.height, ld.width), dtype=np.float32) * 10.0
  mask = np.zeros((ld.height, ld.width), dtype=np.bool_)
  mask[10:20, 30:40] = True
  depth_map[mask] = 8.0
  det = DetectionStub([30, 10, 40, 20], has_mask=True, mask=mask)
  objs = LeftD._detections_to_objects(ld, [det], depth_map, timestamp=1.0)
  assert len(objs) == 1
  obj = objs[0]
  assert math.isclose(obj.dRel, 8.0, rel_tol=1e-3)
  assert obj.depthSource == obj.depthSource.maskMedian


def test_bbox_depth_fallback():
  ld = make_ld()
  depth_map = np.ones((ld.height, ld.width), dtype=np.float32) * 15.0
  det = DetectionStub([30, 10, 40, 20], has_mask=False)
  objs = LeftD._detections_to_objects(ld, [det], depth_map, timestamp=1.0)
  assert len(objs) == 1
  obj = objs[0]
  assert math.isclose(obj.dRel, 15.0, rel_tol=1e-3)
  assert obj.depthSource == obj.depthSource.bboxCenter
