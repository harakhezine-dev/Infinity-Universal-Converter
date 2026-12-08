from scripts.prepare_licensing_package import _synchronize_third_party_notices


def test_selected_qt_license_replaces_stale_unselected_notice():
    source = (
        "# Third-party runtime notices\n\n"
        "Qt license mode: UNSELECTED. Redistribution is NOT cleared by this build.\n"
    )

    result = _synchronize_third_party_notices(source)

    assert "Qt license mode: UNSELECTED" not in result
    assert "Qt license mode: LGPL-3.0-only selected" in result
    assert "Redistribution is NOT cleared by this build" in result
    assert result.count("Qt license mode:") == 1
    assert "## Selected application and Qt licensing model" in result


def test_third_party_notice_synchronization_is_idempotent():
    source = "# Third-party runtime notices\n"
    once = _synchronize_third_party_notices(source)
    twice = _synchronize_third_party_notices(once)

    assert twice == once
    assert twice.count("## Selected application and Qt licensing model") == 1
    assert twice.count("Qt license mode:") == 1
