from opendbc.car.tesla.values import CAR as TESLA

BRANDS = (TESLA,)
PLATFORMS: dict[str, TESLA] = {str(platform): platform for brand in BRANDS for platform in brand}
