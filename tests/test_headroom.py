import subprocess
import threading
from types import SimpleNamespace

import pytest

from sectionmark.evaluate import headroom
from sectionmark.evaluate.headroom import Headroom, LowMemory


@pytest.fixture
def readings(monkeypatch):
    """Plays a list of readings and then repeats the last one."""
    def use(*pairs):
        left = [{"graphics": g, "main": m} for g, m in pairs]
        monkeypatch.setattr(headroom, "free_memory",
                            lambda: left.pop(0) if len(left) > 1 else left[0])

    return use


def test_enough_memory_passes_and_the_lowest_reading_is_kept(readings):
    readings((10.0, 8.0), (4.5, 6.0), (7.0, 3.5))
    room = Headroom(4, 3)
    for _ in range(3):
        room.check()
    assert room.lowest == {"graphics": 4.5, "main": 3.5}


@pytest.mark.parametrize("graphics, main, message", [
    (3.9, 8.0, "Only 3.9 GB of graphics memory is free. The limit is 4 GB."),
    (8.0, 2.9, "Only 2.9 GB of main memory is free. The limit is 3 GB."),
])
def test_too_little_of_either_kind_is_refused(readings, graphics, main, message):
    readings((graphics, main))
    with pytest.raises(LowMemory, match=message):
        Headroom(4, 3).check()


def test_nothing_starts_when_memory_is_short_at_the_beginning(readings):
    readings((1.0, 8.0))
    with pytest.raises(LowMemory), Headroom(4, 3).watch(lambda problem: None):
        pytest.fail("the block must not run")


def test_a_running_evaluation_is_stopped_from_the_thread(readings):
    readings((10.0, 8.0), (10.0, 8.0), (2.0, 8.0))
    problems, stopped = [], threading.Event()

    def stop(problem):
        problems.append(problem)
        stopped.set()

    room = Headroom(4, 3)
    with room.watch(stop, every=0.01):
        assert stopped.wait(5)  # stands for a request that never comes back
    assert problems == ["Only 2.0 GB of graphics memory is free. The limit is 4 GB."]
    assert room.lowest["graphics"] == 2.0


def test_the_thread_ends_with_the_block(readings):
    readings((10.0, 8.0))
    with Headroom(4, 3).watch(lambda problem: None, every=0.01):
        pass
    assert "headroom" not in [t.name for t in threading.enumerate()]


def test_a_card_that_does_not_answer_counts_as_trouble(monkeypatch):
    def lost(command, **options):
        raise subprocess.CalledProcessError(15, command, "GPU is lost.")

    monkeypatch.setattr(headroom.shutil, "which", lambda name: name)
    monkeypatch.setattr(headroom.subprocess, "run", lost)
    with pytest.raises(LowMemory, match="does not say"):
        Headroom().check()


def test_the_fullest_card_counts(monkeypatch):
    monkeypatch.setattr(headroom.shutil, "which", lambda name: name)
    monkeypatch.setattr(headroom.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(stdout="10240\n2048\n"))
    assert headroom.free_gpu() == 2.0


def test_a_machine_without_a_card_is_judged_by_its_main_memory(monkeypatch):
    monkeypatch.setattr(headroom.shutil, "which", lambda name: None)
    monkeypatch.setattr(headroom, "free_ram", lambda: 8.0)
    room = Headroom(4, 3)
    room.check()
    assert room.lowest == {"main": 8.0}
