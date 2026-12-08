import httpx
import pytest

from app.api.schemas import WalkEstimate
from app.modules.gis import service, valhalla

FROM = (24.1372, 120.6869)  # (lat, lon), near Taichung station
TO = (24.1426, 120.6813)

# Google's polyline example, read at precision 6 (Valhalla's precision).
SAMPLE_SHAPE = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
SAMPLE_POINTS = [(-12.02, 3.85), (-12.095, 4.07), (-12.6453, 4.3252)]  # (lon, lat)


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def ok_response(request):
    return httpx.Response(200, json={"trip": {"status": 0, "legs": [{"shape": SAMPLE_SHAPE}],
                                              "summary": {"time": 690.8, "length": 0.896}}})


def flat(points):
    return [v for p in points for v in p]


def test_decode_shape_uses_precision_6_and_lon_lat_order():
    assert flat(valhalla.decode_shape(SAMPLE_SHAPE)) == pytest.approx(flat(SAMPLE_POINTS))


def test_route_asks_pedestrian_and_reads_summary():
    seen = {}

    def handler(request):
        seen["body"] = request.read()
        return ok_response(request)

    duration_s, distance_m, coords = valhalla.route(FROM, TO, client=mock_client(handler))
    assert b'"costing":"pedestrian"' in seen["body"].replace(b" ", b"")
    assert (duration_s, distance_m) == (691, 896)
    assert flat(coords) == pytest.approx(flat(SAMPLE_POINTS))


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(400, json={"error_code": 442, "error": "No path could be found"}),
    lambda r: httpx.Response(200, text="not json"),
    lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
])
def test_route_failures_raise_valhalla_error(handler):
    with pytest.raises(valhalla.ValhallaError):
        valhalla.route(FROM, TO, client=mock_client(handler))


def test_walk_route_uses_valhalla(monkeypatch):
    monkeypatch.setattr(valhalla, "route", lambda a, b, client=None: (691, 896, SAMPLE_POINTS))
    r = service.walk_route(*FROM, *TO)
    assert (r.method, r.duration_s, r.distance_m) == ("valhalla", 691, 896)
    assert r.coordinates == SAMPLE_POINTS


def test_walk_route_falls_back_to_straight_line(monkeypatch):
    def fail(a, b, client=None):
        raise valhalla.ValhallaError("down")

    monkeypatch.setattr(valhalla, "route", fail)
    r = service.walk_route(*FROM, *TO)
    straight = 825.7  # metres between FROM and TO, measured with PostGIS ST_Distance(geography)
    assert r.method == "fallback"
    assert r.distance_m == pytest.approx(straight * 1.3, rel=0.01)
    assert r.duration_s == pytest.approx(straight * 1.3 / 1.2, rel=0.01)
    assert r.coordinates == [(FROM[1], FROM[0]), (TO[1], TO[0])]


def test_endpoint_returns_route(client, monkeypatch):
    monkeypatch.setattr(valhalla, "route", lambda a, b, client=None: (691, 896, SAMPLE_POINTS))
    r = client.get("/routes/walk", params={"from_lat": FROM[0], "from_lon": FROM[1], "to_lat": TO[0], "to_lon": TO[1]})
    assert r.status_code == 200
    assert r.json() == {"duration_s": 691, "distance_m": 896, "method": "valhalla",
                        "coordinates": [list(p) for p in SAMPLE_POINTS]}


MATRIX_OK = {"sources_to_targets": [[
    {"from_index": 0, "to_index": 0, "time": 216.4, "distance": 0.276},
    {"from_index": 0, "to_index": 1, "time": None, "distance": None},
]]}


def test_matrix_asks_pedestrian_and_reads_rows():
    seen = {}

    def handler(request):
        seen["path"], seen["body"] = request.url.path, request.read()
        return httpx.Response(200, json=MATRIX_OK)

    rows = valhalla.matrix(FROM, [TO, TO], client=mock_client(handler))
    assert seen["path"] == "/sources_to_targets"
    assert b'"costing":"pedestrian"' in seen["body"].replace(b" ", b"")
    assert rows == [(216, 276), None]


def test_matrix_length_mismatch_raises():
    with pytest.raises(valhalla.ValhallaError):
        valhalla.matrix(FROM, [TO, TO, TO], client=mock_client(lambda r: httpx.Response(200, json=MATRIX_OK)))


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(400, json={"error_code": 171}),
    lambda r: httpx.Response(200, text="not json"),
    lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")),
])
def test_matrix_failures_raise_valhalla_error(handler):
    with pytest.raises(valhalla.ValhallaError):
        valhalla.matrix(FROM, [TO], client=mock_client(handler))


def test_walk_times_uses_matrix_and_falls_back_per_stop(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda o, t, client=None: [(216, 276), None])
    walks = service.walk_times(FROM, {7: TO, 8: TO})
    assert walks[7] == WalkEstimate(duration_s=216, distance_m=276, method="valhalla")
    assert walks[8].method == "fallback" and walks[8].duration_s > 0


def test_walk_times_all_fallback_when_valhalla_fails(monkeypatch):
    def fail(o, t, client=None):
        raise valhalla.ValhallaError("down")

    monkeypatch.setattr(valhalla, "matrix", fail)
    walk = service.walk_times(FROM, {7: TO})[7]
    straight = 825.7  # same measurement as test_walk_route_falls_back_to_straight_line
    assert walk.method == "fallback"
    assert walk.distance_m == pytest.approx(straight * 1.3, rel=0.01)
    assert walk.duration_s == pytest.approx(straight * 1.3 / 1.2, rel=0.01)


def test_walk_times_empty_targets_skips_valhalla(monkeypatch):
    monkeypatch.setattr(valhalla, "matrix", lambda *a, **k: pytest.fail("called"))
    assert service.walk_times(FROM, {}) == {}
