"""Tests for filesystem browsing API."""
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from codeharness.api.server import app


@pytest.fixture
def client():
    """Create test client."""
    return TestClient(app)


def test_get_common_locations(client):
    """Test getting common accessible directories."""
    response = client.get("/api/filesystem/locations")

    assert response.status_code == 200
    data = response.json()
    assert "locations" in data
    assert isinstance(data["locations"], list)

    # Should have at least home directory
    assert len(data["locations"]) > 0

    # Each location should have name and path
    for location in data["locations"]:
        assert "name" in location
        assert "path" in location
        assert isinstance(location["name"], str)
        assert isinstance(location["path"], str)


def test_get_directories_home(client):
    """Test getting directories from home."""
    home = str(Path.home())
    response = client.get(f"/api/filesystem/directories?path={home}")

    assert response.status_code == 200
    data = response.json()

    assert "path" in data
    assert "parent" in data
    assert "directories" in data
    assert isinstance(data["directories"], list)

    # Path should be normalized
    assert data["path"] == home

    # Each directory should have name and path
    for directory in data["directories"]:
        assert "name" in directory
        assert "path" in directory


def test_get_directories_with_tilde(client):
    """Test that tilde expansion works."""
    response = client.get("/api/filesystem/directories?path=~")

    assert response.status_code == 200
    data = response.json()

    # Should expand to actual home directory
    assert data["path"] == str(Path.home())


def test_get_directories_nonexistent(client):
    """Test error when path does not exist."""
    response = client.get("/api/filesystem/directories?path=/nonexistent/path/that/does/not/exist")

    assert response.status_code == 404
    assert "does not exist" in response.json()["detail"].lower()


def test_get_directories_not_a_directory(client, tmp_path):
    """Test error when path is not a directory."""
    # Create a file
    test_file = tmp_path / "test.txt"
    test_file.write_text("test")

    response = client.get(f"/api/filesystem/directories?path={test_file}")

    assert response.status_code == 400
    assert "not a directory" in response.json()["detail"].lower()


def test_get_directories_permission_denied(client):
    """Test error when permission is denied."""
    # Try to access a typically restricted directory
    # This test is platform-specific and may need adjustment
    restricted_paths = [
        "/private/var/root",  # macOS
        "/root",  # Linux
    ]

    for path in restricted_paths:
        if Path(path).exists():
            response = client.get(f"/api/filesystem/directories?path={path}")

            # Should either be forbidden or succeed (if running as root)
            assert response.status_code in [200, 403]

            if response.status_code == 403:
                assert "permission" in response.json()["detail"].lower()
            break


def test_get_directories_empty_directory(client, tmp_path):
    """Test that empty directories are handled correctly."""
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    response = client.get(f"/api/filesystem/directories?path={empty_dir}")

    assert response.status_code == 200
    data = response.json()

    assert data["path"] == str(empty_dir)
    assert data["directories"] == []


def test_get_directories_with_subdirectories(client, tmp_path):
    """Test listing subdirectories."""
    # Create some subdirectories
    (tmp_path / "dir1").mkdir()
    (tmp_path / "dir2").mkdir()
    (tmp_path / "dir3").mkdir()

    # Create a file (should not be included)
    (tmp_path / "file.txt").write_text("test")

    response = client.get(f"/api/filesystem/directories?path={tmp_path}")

    assert response.status_code == 200
    data = response.json()

    assert len(data["directories"]) == 3
    dir_names = {d["name"] for d in data["directories"]}
    assert dir_names == {"dir1", "dir2", "dir3"}


def test_get_directories_hidden_excluded(client, tmp_path):
    """Test that hidden directories are excluded by default."""
    # Create visible and hidden directories
    (tmp_path / "visible").mkdir()
    (tmp_path / ".hidden").mkdir()

    response = client.get(f"/api/filesystem/directories?path={tmp_path}")

    assert response.status_code == 200
    data = response.json()

    # Should only include visible directory
    assert len(data["directories"]) == 1
    assert data["directories"][0]["name"] == "visible"


def test_get_directories_sorted(client, tmp_path):
    """Test that directories are sorted by name."""
    # Create directories in non-alphabetical order
    (tmp_path / "zebra").mkdir()
    (tmp_path / "apple").mkdir()
    (tmp_path / "banana").mkdir()

    response = client.get(f"/api/filesystem/directories?path={tmp_path}")

    assert response.status_code == 200
    data = response.json()

    names = [d["name"] for d in data["directories"]]
    assert names == ["apple", "banana", "zebra"]


def test_get_directories_parent_path(client, tmp_path):
    """Test that parent path is correctly returned."""
    subdir = tmp_path / "subdir"
    subdir.mkdir()

    response = client.get(f"/api/filesystem/directories?path={subdir}")

    assert response.status_code == 200
    data = response.json()

    assert data["parent"] == str(tmp_path)


def test_get_directories_root_has_no_parent(client):
    """Test that root directory has no parent."""
    response = client.get("/api/filesystem/directories?path=/")

    assert response.status_code == 200
    data = response.json()

    # Root should have no parent
    assert data["parent"] is None or data["parent"] == "/"


def test_symlink_resolution(client, tmp_path):
    """Test that symbolic links are resolved correctly."""
    # Create a directory and a symlink to it
    real_dir = tmp_path / "real"
    real_dir.mkdir()

    link_dir = tmp_path / "link"
    link_dir.symlink_to(real_dir)

    response = client.get(f"/api/filesystem/directories?path={link_dir}")

    assert response.status_code == 200
    data = response.json()

    # Path should be resolved to real path
    assert Path(data["path"]).resolve() == real_dir.resolve()
