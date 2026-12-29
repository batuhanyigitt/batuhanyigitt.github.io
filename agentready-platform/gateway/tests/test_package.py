"""The customer package: the plugin, readable for its owner, and nothing of the business code."""

from __future__ import annotations

import io
import zipfile

import pytest
from conftest import sign_in

from agentready_gateway import package


def test_the_package_has_the_plugin_and_nothing_else():
    version, body = package.plugin()
    with zipfile.ZipFile(io.BytesIO(body)) as zipped:
        assert zipped.testzip() is None
        names = zipped.namelist()
        texts = b"".join(zipped.read(name) for name in names).lower()
    assert sorted(names) == [f"agentready-connector/{name}" for name in (
        "LICENSE.txt", "agentready-connector.php", "languages/agentready-connector-pl_PL.mo",
        "languages/agentready-connector-pl_PL.po", "readme.txt", "uninstall.php")]
    assert version.count(".") == 2 and len(body) < 200_000
    # WordPress shows the version of the readme, so both must be the same.
    assert f"stable tag: {version}\n".encode() in texts and f"= {version} =".encode() in texts
    # Calculations, rules, prompts, addresses of our servers and keys stay on the server.
    for word in (b"margin", b"campaign_stress", b"openai", b"anthropic", b"whsec_", b"sk_live", b"sk-ant", b"optimi",
                 b"localhost:3000", b"system prompt"):
        assert word not in texts, word


def test_other_files_in_the_folder_are_never_packed(tmp_path):
    for name in ("agentready-connector.php", ".env", "notes.py", "tests/x.php", "languages/draft.txt",
                 "languages/agentready-connector-pl_PL.mo"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("x")
    assert sorted(package.files(tmp_path)) == ["agentready-connector.php", "languages/agentready-connector-pl_PL.mo"]


@pytest.mark.db
def test_only_people_who_are_signed_in_download_it(make_client, world):
    client = make_client()
    assert client.get("/connector/plugin").status_code == 401
    got = client.get("/connector/plugin", headers=sign_in(client, "owner@a.example"))
    assert got.status_code == 200 and got.content[:2] == b"PK" and ".zip" in got.headers["content-disposition"]
