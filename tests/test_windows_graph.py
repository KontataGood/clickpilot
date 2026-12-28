import pytest

from tools.check_windows_graph import check, main


def row(name, *deps):
    return dict(
        filename=f"{name}-1.0-py3-none-any.whl",
        sha256="a" * 64,
        metadata_sha256="b" * 64,
        python=">=3.10",
        deps=deps,
    )


def test_marker_selection_and_cycle():
    rows = [
        row(
            "a",
            'b; os_name == "nt" and platform_machine == "AMD64"',
            'Pillow; python_version == "3.11"',
            'absent; extra == "test"',
            'posix; sys_platform == "linux"',
        ),
        row("b", "a"),
    ]
    assert check(rows, {"a": "1.0", "b": "1.0"}, {"a"}) == {"a": {"b"}, "b": {"a"}}


@pytest.mark.parametrize(
    "spec",
    [
        'colorama; sys_platform == "win32"',
        "packaging>=24",
        "b[more]",
        "b @ https://example.invalid/x",
    ],
)
def test_missing_or_incompatible(spec):
    with pytest.raises(ValueError, match="requires"):
        check([row("a", spec), row("b")], {"a": "1.0", "b": "1.0"}, {"a"})


@pytest.mark.parametrize(
    "change",
    [
        {"python": "<3.12"},
        {"filename": "a-1.0-cp311-cp311-win_amd64.whl"},
        {"filename": "a-1.0-cp312-cp312-win_arm64.whl"},
    ],
)
def test_target_rejection(change):
    with pytest.raises(ValueError, match="Target mismatch"):
        check([row("a") | change], {"a": "1.0"}, {"a"})


def test_inventory(capsys):
    main()
    assert "runtime 16 lab 29 edges 28" in capsys.readouterr().out
