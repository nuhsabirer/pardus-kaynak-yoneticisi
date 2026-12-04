"""cgroup_info.py birim testleri — sahte /sys/fs/cgroup ve /proc ağaçlarıyla."""

import pytest

from kaynak_yoneticisi import cgroup_info
from kaynak_yoneticisi.units import UnitRef


def make_cgroup_tree(root, system="cpuset cpu io memory pids", user="memory pids"):
    root.joinpath("cgroup.controllers").write_text(system + "\n")
    mgr = root / "user.slice" / "user-1000.slice" / "user@1000.service"
    mgr.mkdir(parents=True)
    mgr.joinpath("cgroup.controllers").write_text(user + "\n")
    return root


def test_detect_v2_with_cpu_not_delegated(tmp_path):
    st = cgroup_info.detect(root=str(make_cgroup_tree(tmp_path)), uid=1000)
    assert st.is_v2
    assert st.system_cpu_ok and st.system_memory_ok
    assert st.user_memory_ok and not st.user_cpu_ok
    problems = st.problems()
    assert len(problems) == 1 and "'cpu'" in problems[0] and "delege" in problems[0]


def test_detect_v2_fully_delegated(tmp_path):
    root = make_cgroup_tree(tmp_path, user="cpu memory pids")
    st = cgroup_info.detect(root=str(root), uid=1000)
    assert st.user_cpu_ok and st.user_memory_ok
    assert st.problems() == []


def test_detect_hybrid_or_v1_is_not_v2(tmp_path):
    (tmp_path / "unified").mkdir()  # hibrit modda kökte cgroup.controllers yoktur
    st = cgroup_info.detect(root=str(tmp_path), uid=1000)
    assert not st.is_v2 and not st.user_cpu_ok
    assert "cgroup v2" in st.problems()[0]


def test_detect_without_user_session(tmp_path):
    tmp_path.joinpath("cgroup.controllers").write_text("cpu memory\n")
    st = cgroup_info.detect(root=str(tmp_path), uid=1000)
    assert st.is_v2 and st.user_controllers == frozenset()


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/system.slice/apt-daily-upgrade.service", UnitRef("apt-daily-upgrade.service", "system")),
        (
            "/user.slice/user-1000.slice/user@1000.service/app.slice/app-gnome-firefox-42.scope",
            UnitRef("app-gnome-firefox-42.scope", "user"),
        ),
        ("/user.slice/user-1000.slice/session-2.scope", UnitRef("session-2.scope", "system")),
        ("/user.slice/user-1000.slice/user@1000.service/init.scope", UnitRef("init.scope", "user")),
        # birim içindeki adsız alt cgroup atlanır
        ("/system.slice/docker.service/payload", UnitRef("docker.service", "system")),
        # user@ biriminin kendisi (alt cgroup'u yoksa) sistem birimidir
        ("/user.slice/user-1000.slice/user@1000.service", UnitRef("user@1000.service", "system")),
        ("/", None),
        ("/user.slice", None),
    ],
)
def test_parse_cgroup_path(path, expected):
    assert cgroup_info.parse_cgroup_path(path) == expected


def write_proc(tmp_path, pid, content):
    d = tmp_path / str(pid)
    d.mkdir()
    d.joinpath("cgroup").write_text(content)


def test_unit_for_pid_own_user_unit(tmp_path):
    write_proc(tmp_path, 42, "0::/user.slice/user-1000.slice/user@1000.service/app.slice/app-x.scope\n")
    assert cgroup_info.unit_for_pid(42, proc=str(tmp_path), uid=1000) == UnitRef("app-x.scope", "user")


def test_unit_for_pid_other_users_unit_maps_to_their_manager(tmp_path):
    write_proc(tmp_path, 43, "0::/user.slice/user-1001.slice/user@1001.service/app.slice/app-y.scope\n")
    assert cgroup_info.unit_for_pid(43, proc=str(tmp_path), uid=1000) == UnitRef("user@1001.service", "system")


def test_unit_for_pid_missing_process(tmp_path):
    assert cgroup_info.unit_for_pid(99999, proc=str(tmp_path), uid=1000) is None


def test_unit_for_pid_v1_only(tmp_path):
    write_proc(tmp_path, 44, "4:memory:/system.slice/foo.service\n")
    assert cgroup_info.unit_for_pid(44, proc=str(tmp_path), uid=1000) is None


def test_session_scope_flag():
    assert UnitRef("session-2.scope", "system").is_session_scope
    assert not UnitRef("app-x.scope", "user").is_session_scope


def test_display_name_unescapes_systemd_bytes():
    ref = UnitRef(r"app-gnome-org.gnome.Evolution\x2dalarm\x2dnotify-1763.scope", "user")
    assert ref.display_name == "app-gnome-org.gnome.Evolution-alarm-notify-1763.scope"
    assert UnitRef("cron.service", "system").display_name == "cron.service"
