from selfdrive.gridd.grid import GridConfig, GridMap


def test_mark_box_updates_occupancy_and_cost():
  config = GridConfig(resolution=1.0, forward_range=(0.0, 10.0), lateral_range=(-5.0, 5.0))
  grid = GridMap(config)

  grid.mark_box(5.0, 0.0, length_m=2.0, width_m=2.0, prob=0.8, cost=75.0)

  row = int((5.0 - config.forward_range[0]) / config.resolution)
  col = int((0.0 - config.lateral_range[0]) / config.resolution)

  assert 0.79 <= grid.occupancy[row, col] <= 0.81
  assert grid.cost[row, col] >= 75.0


def test_raise_path_cost_decays():
  config = GridConfig(resolution=1.0, forward_range=(0.0, 10.0), lateral_range=(-5.0, 5.0))
  grid = GridMap(config)

  path = [(2.0, 0.0), (3.0, 0.0), (4.0, 0.0)]
  grid.raise_path_cost(path, max_cost=100.0, decay=0.5)

  rows = [int((pt[0] - config.forward_range[0]) / config.resolution) for pt in path]
  col = int((0.0 - config.lateral_range[0]) / config.resolution)

  costs = [grid.cost[row, col] for row in rows]
  assert costs[0] >= 99.0
  assert costs[1] < costs[0]
  assert costs[2] < costs[1]
  assert all(cost >= config.base_cost for cost in costs)

