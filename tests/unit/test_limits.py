"""limits.py birim testleri — sistem gerektirmez, her makinede çalışır."""

import pytest

from kaynak_yoneticisi.errors import InvalidLimitsError
from kaynak_yoneticisi.limits import INFINITY, MIN_MEMORY, Limits, mib


# ---------------------------------------------------------------- doğrulama

def test_empty_limits_are_valid_and_empty():
    assert Limits().validate(cpu_count=2) == []
    assert Limits().is_empty


@pytest.mark.parametrize("cpu", [1, 30, 50.5, 200])
def test_cpu_in_range_is_valid(cpu):
    assert Limits(cpu_percent=cpu).validate(cpu_count=2) == []


@pytest.mark.parametrize("cpu", [0, 0.5, -10, 201, float("nan"), True, "30"])
def test_cpu_out_of_range_or_wrong_type_is_rejected(cpu):
    assert Limits(cpu_percent=cpu).validate(cpu_count=2)


def test_cpu_upper_bound_depends_on_core_count():
    assert Limits(cpu_percent=400).validate(cpu_count=4) == []
    problems = Limits(cpu_percent=400).validate(cpu_count=2)
    assert problems and "%200" in problems[0]


def test_memory_below_minimum_is_rejected():
    assert Limits(memory_max=MIN_MEMORY - 1).validate()
    assert Limits(memory_max=MIN_MEMORY).validate() == []


def test_swap_zero_is_allowed():
    assert Limits(memory_swap_max=0).validate() == []


def test_high_greater_than_max_is_rejected():
    assert Limits(memory_high=mib(600), memory_max=mib(512)).validate()


def test_high_vs_max_ignores_infinity():
    assert Limits(memory_high=mib(600), memory_max=INFINITY).validate() == []


def test_unlimited_is_valid():
    assert Limits.unlimited().validate(cpu_count=1) == []


def test_check_raises_with_all_problems():
    with pytest.raises(InvalidLimitsError) as exc:
        Limits(cpu_percent=0, memory_max=1).check(cpu_count=2)
    assert len(exc.value.problems) == 2


# ---------------------------------------------------------------- Limits.simple

def test_simple_sets_soft_limit_and_disables_swap():
    lim = Limits.simple(cpu_percent=30, memory_max=mib(512))
    assert lim.memory_high == int(mib(512) * 0.9)
    assert lim.memory_swap_max == 0
    assert lim.validate(cpu_count=2) == []


def test_simple_with_swap_allowed_leaves_swap_untouched():
    assert Limits.simple(memory_max=mib(512), allow_swap=True).memory_swap_max is None


def test_simple_without_memory_touches_only_cpu():
    lim = Limits.simple(cpu_percent=50)
    assert lim == Limits(cpu_percent=50)


# ---------------------------------------------------------------- systemd özellikleri

def test_cpu_percent_maps_to_usec_per_sec():
    # systemd: CPUQuota=30% ⇔ CPUQuotaPerSecUSec=300000
    assert Limits(cpu_percent=30).to_properties() == [("CPUQuotaPerSecUSec", 300_000)]


def test_none_fields_are_not_sent():
    assert Limits(memory_max=mib(512)).to_properties() == [("MemoryMax", mib(512))]


def test_unlimited_sends_uint64_max_everywhere():
    props = dict(Limits.unlimited().to_properties())
    assert set(props) == {"CPUQuotaPerSecUSec", "MemoryHigh", "MemoryMax", "MemorySwapMax"}
    assert all(v == INFINITY for v in props.values())


@pytest.mark.parametrize(
    "lim",
    [
        Limits(cpu_percent=30, memory_high=mib(460), memory_max=mib(512), memory_swap_max=0),
        Limits(cpu_percent=33.5),
        Limits.unlimited(),
    ],
)
def test_properties_round_trip(lim):
    assert Limits.from_properties(dict(lim.to_properties())) == lim


def test_from_properties_keeps_integer_percent_as_int():
    lim = Limits.from_properties({"CPUQuotaPerSecUSec": 500_000})
    assert lim.cpu_percent == 50 and isinstance(lim.cpu_percent, int)


# ---------------------------------------------------------------- JSON

def test_dict_round_trip_with_infinity():
    lim = Limits(cpu_percent=30, memory_max=INFINITY, memory_swap_max=0)
    data = lim.to_dict()
    assert data == {"cpu_percent": 30, "memory_max": "infinity", "memory_swap_max": 0}
    assert Limits.from_dict(data) == lim


def test_from_dict_rejects_unknown_keys():
    with pytest.raises(InvalidLimitsError):
        Limits.from_dict({"cpu": 30})


@pytest.mark.parametrize("bad", [{"memory_max": "512M"}, {"memory_max": 1.5}, {"cpu_percent": True}])
def test_from_dict_rejects_wrong_types(bad):
    with pytest.raises(InvalidLimitsError):
        Limits.from_dict(bad)


def test_from_dict_rejects_non_object():
    with pytest.raises(InvalidLimitsError):
        Limits.from_dict([30])


# ---------------------------------------------------------------- gösterim

def test_describe_is_human_readable():
    text = Limits.simple(cpu_percent=30, memory_max=mib(512)).describe()
    assert "CPU %30" in text and "512 MiB" in text and "takas kapalı" in text


def test_format_bytes_small_values_are_not_zero():
    from kaynak_yoneticisi.limits import format_bytes

    assert format_bytes(700 * 1024) == "700 KiB"
    assert format_bytes(300) == "1 KiB"
    assert format_bytes(mib(512)) == "512 MiB"
    assert format_bytes(2 * 1024**3) == "2 GiB"
