"""Copia arhivelor automate pe al doilea disc."""
import os
import zipfile

import pytest

import hflab.backup as B
import hflab.prefs as P


@pytest.fixture
def disk(tmp_path, monkeypatch):
    store = {"auto_backup": "zilnic", "auto_backup_keep": 2}
    monkeypatch.setattr(P, "get", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(P, "put", lambda k, v: store.__setitem__(k, v))
    monkeypatch.setattr(P, "machine", lambda: "laptop · 28 fire · 31 GB")
    home = tmp_path / "app"
    home.mkdir()
    (home / "memorie.json").write_text("{}")
    monkeypatch.setattr(B, "BASE", home)
    monkeypatch.setattr(B, "AUTO_DIR", home / "exporturi" / "automate")
    monkeypatch.setattr(B, "default_selection", lambda: ["memorie.json"])
    monkeypatch.setattr(B, "models", lambda: [])
    monkeypatch.setitem(B.AUTO, "second", "")
    drive = tmp_path / "hdd"
    drive.mkdir()
    return drive


def names(drive):
    return sorted(p.name for p in drive.rglob("*") if p.is_file())


def test_copies_prunes_and_leaves_other_files_alone(disk):
    B.second_save(str(disk))
    other = disk / B.SECOND / "dell"
    other.mkdir()
    (other / "hflab-auto-20200101-000000.zip").write_text("copia altui calculator")
    mine = next(p for p in (disk / B.SECOND).iterdir() if p.name.startswith("laptop"))
    (mine / "note.txt").write_text("al meu")
    for _ in range(3):
        B.auto_run()
    copies = sorted(p.name for p in mine.glob("*.zip"))
    assert copies == sorted(p.name for p in B.auto_list()) and len(copies) == 2
    assert zipfile.ZipFile(mine / copies[-1]).testzip() is None
    assert (other / "hflab-auto-20200101-000000.zip").exists() and (mine / "note.txt").exists()
    assert "este conectat" in B.second_status() and B.mirror() == 0  # nimic nou de copiat


def test_unplugged_disk_is_never_recreated(disk, tmp_path):
    B.second_save(str(disk))
    away = tmp_path / "scos"
    disk.rename(away)
    disk.mkdir()  # punctul de montare rămâne gol
    path, _ = B.auto_run()
    assert names(disk) == [] and list(disk.iterdir()) == []
    assert "nu este conectat" in B.second_status() and os.path.exists(path)
    disk.rmdir()
    away.rename(disk)
    assert B.mirror() == 1 and os.path.basename(path) in names(disk)  # se completează după conectare


def test_failed_copy_keeps_the_local_one(disk, monkeypatch):
    B.second_save(str(disk))

    def full(src, dst):
        open(dst, "wb").write(b"jumatate")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(B.shutil, "copyfile", full)
    path, _ = B.auto_run()
    assert os.path.exists(path) and "No space left" in B.second_status()
    assert not [n for n in names(disk) if n.endswith(".partial")]


def test_choice_is_checked(disk, tmp_path, monkeypatch):
    assert "Nu găsesc" in B.second_save(str(tmp_path / "lipsa")) and not (tmp_path / "lipsa").exists()
    assert "același disc" in B.second_save(str(disk))
    assert "oprită" in B.second_save("") and B.mirror() == 0
    assert "auto_second" in B.LOCAL_KEYS  # la mutare, celălalt calculator își alege singur discul


def test_same_second_archives_keep_the_newest(disk, monkeypatch):
    B.second_save(str(disk))
    monkeypatch.setattr(B.time, "strftime", lambda *a: "20260101-000000")  # „-3.zip” se sortează înaintea lui „.zip”
    for _ in range(4):
        B.auto_run()
        assert {p.name for p in B.auto_list()} <= set(names(disk))
