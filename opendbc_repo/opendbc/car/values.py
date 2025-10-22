from opendbc.car.brownpanda.values import CAR as BROWNPANDA

# Only BrownPanda platforms remain after RK3588 migration.
BRANDS = (BROWNPANDA,)

PLATFORMS = {str(platform): platform for platform in BROWNPANDA}
