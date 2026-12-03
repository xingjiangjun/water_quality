import pandas as pd

from app.services import time_alignment


def _series(rows):
    return time_alignment.prepare_series(
        pd.DataFrame(rows, columns=["timestamp", "value"]),
        time_column="timestamp",
        value_columns=["value"],
    )


def test_match_is_inclusive_at_sixty_seconds_and_has_audit_fields():
    series = _series([("2026-01-01 10:01:00", 0.2)])
    result = time_alignment.match_requests(
        [{"request_id": "image-1", "desired_time": "2026-01-01 10:00:00"}],
        series,
    )[0]
    assert result["status"] == "matched"
    assert result["delta_seconds"] == 60.0
    assert result["values"]["value"] == 0.2
    assert result["rule_version"] == time_alignment.ALIGNMENT_RULE_VERSION


def test_match_rejects_more_than_sixty_seconds_and_equidistant_candidates():
    too_far = _series([("2026-01-01 10:01:00.001", 0.2)])
    assert time_alignment.match_requests(
        [{"request_id": "far", "desired_time": "2026-01-01 10:00:00"}], too_far
    )[0]["status"] == "no_candidate"

    tied = _series([
        ("2026-01-01 09:59:30", 0.1),
        ("2026-01-01 10:00:30", 0.2),
    ])
    assert time_alignment.match_requests(
        [{"request_id": "tie", "desired_time": "2026-01-01 10:00:00"}], tied
    )[0]["status"] == "ambiguous_equidistant"


def test_match_rejects_conflicting_values_at_same_source_time():
    series = _series([
        ("2026-01-01 10:00:00", 0.2),
        ("2026-01-01 10:00:00", 0.3),
    ])
    result = time_alignment.match_requests(
        [{"request_id": "image-1", "desired_time": "2026-01-01 10:00:00"}], series
    )[0]
    assert result["status"] == "source_conflict"
    assert result["values"] is None


def test_one_source_sample_is_assigned_only_to_closest_image():
    series = _series([("2026-01-01 10:00:00", 0.2)])
    results = time_alignment.match_requests([
        {"request_id": "near", "desired_time": "2026-01-01 10:00:01"},
        {"request_id": "far", "desired_time": "2026-01-01 10:00:20"},
    ], series)
    assert [item["status"] for item in results] == ["matched", "duplicate_source"]


def test_equal_competitors_are_all_excluded_instead_of_arbitrarily_chosen():
    series = _series([("2026-01-01 10:00:00", 0.2)])
    results = time_alignment.match_requests([
        {"request_id": "before", "desired_time": "2026-01-01 09:59:50"},
        {"request_id": "after", "desired_time": "2026-01-01 10:00:10"},
    ], series)
    assert {item["status"] for item in results} == {"duplicate_source_tie"}


def test_timezone_values_are_compared_as_beijing_wall_time():
    series = _series([("2026-01-01T10:00:00+08:00", 0.2)])
    result = time_alignment.match_requests(
        [{"request_id": "image-1", "desired_time": "2026-01-01 10:00:00"}], series
    )[0]
    assert result["status"] == "matched"
    assert result["delta_seconds"] == 0.0
