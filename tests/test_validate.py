"""Known-answer test for the check that found EIA-930's late California stamps (issue 18)."""

import pandas as pd
import pvlib

from pipeline import config as C
from pipeline.validate import timing_offset


def test_timing_offset_is_zero_for_sunlight_and_one_for_sunlight_an_hour_late():
    ca = C.GRIDS["CA"]
    idx = pd.date_range("2026-06-01", "2026-07-01", freq="h", inclusive="left", tz="UTC")
    loc = pvlib.location.Location(ca.sun_lat, ca.sun_lon, tz=ca.tz)
    sun = loc.get_clearsky(idx + pd.Timedelta(minutes=30), model="ineichen")["ghi"]
    on_time = pd.Series(sun.to_numpy(), index=idx)
    late = on_time.shift(1)  # each value stamped one hour after the sunlight it follows
    assert abs(timing_offset(on_time, ca.sun_lat, ca.sun_lon, ca.tz).loc["2026-06"]) < 1e-9
    assert abs(timing_offset(late, ca.sun_lat, ca.sun_lon, ca.tz).loc["2026-06"] - 1.0) < 0.01
