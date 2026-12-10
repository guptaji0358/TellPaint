"""The very first push of a kernel name: CLI 2.2.5 answers "permission denied", not 404, for a kernel that does not exist."""
import json
import subprocess

import pytest

from tellpaint_worker.errors import TellPaintError
from tellpaint_worker.remote import validation_cli
from tellpaint_worker.remote.config import RemoteConfig
from tellpaint_worker.remote.providers.kaggle import KaggleProvider
from test_remote_preflight import FakeCli

APPROVE = "--approve-gpu-quota"
DENIED = (1, "Cannot access kernel 'me/af-validation-run' (Permission 'kernels.get' was denied). The most likely cause is a "
             "wrong kernel slug. It can also occur if the notebook is private.")
EMPTY = (0, "Not found\r\n")   # as printed by the real CLI
HEADER = "ref,title,author,lastRunTime,totalVotes\r\n"
OTHER = (0, HEADER + "me/af-validation-old,af-validation-old,me,2026-12-01 10:00:00,0\r\n")
OURS = (0, HEADER + "me/af-validation-run,af-validation-run,me,2026-12-01 10:00:00,0\r\n")
TOKEN = "Next Page Token = abc\r\n"


class Cli(FakeCli):
    """``pages``: the answer to each `kernels list` page in turn; the last one repeats."""

    def __init__(self, pages=(EMPTY,), status=DENIED):
        super().__init__(status=status)
        self.pages, self.listed = list(pages), []

    def __call__(self, args):
        res = super().__call__(args)
        if args[:2] != ["kernels", "list"]:
            return res
        self.listed.append(args)
        rc, out = self.pages[min(len(self.listed), len(self.pages)) - 1]
        return subprocess.CompletedProcess(args, rc, out, "")


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("KAGGLE_API_TOKEN", "supersecrettoken123")
    monkeypatch.setattr(validation_cli, "inspect_weights", lambda prov: {"metadata_valid": True, "blockers": []})


def cfg(tmp_path):
    return RemoteConfig(provider="kaggle", kaggle_username="me", kaggle_wheels_dataset="me/wheels",
                        kaggle_weights_dataset="me/weights", state_dir=str(tmp_path / "state"))


def submit(tmp_path, cli):
    c = cfg(tmp_path)
    return validation_cli.main(["submit", APPROVE], c, KaggleProvider(c, runner=cli))


def assert_nothing_started(tmp_path, cli):
    assert not {"datasets", "kernels push"} & ({a[0] for a in cli.calls} | {" ".join(a) for a in cli.calls})
    assert not (tmp_path / "state" / "validation.json").exists()


def test_absent_from_own_kernels_allows_one_push(tmp_path):
    cli = Cli()
    assert submit(tmp_path, cli) == 0 and cli.calls.count(["kernels", "push"]) == 1
    assert cli.listed == [["kernels", "list", "--mine", "-s", "af-validation-run", "-v", "--page-size", "100", "-p", "1"]]
    assert json.loads((tmp_path / "state" / "validation.json").read_text())["state"] == "submitted"


def test_all_pages_are_read_before_deciding(tmp_path):
    cli = Cli(pages=[(0, TOKEN + OTHER[1]), OTHER, EMPTY])
    assert submit(tmp_path, cli) == 0 and [a[-1] for a in cli.listed] == ["1", "2", "3"]
    assert cli.calls.count(["kernels", "push"]) == 1


@pytest.mark.parametrize("pages", [
    [OURS],                                     # the kernel exists
    [(0, TOKEN + OTHER[1]), OURS],              # ... on a later page
    [(0, OURS[1].replace("me/af-validation-run,", "Me/AF-Validation-Run,"))],
    [(1, "connection reset")],                  # listing failed
    [(1, "403 Forbidden")],
    [(1, "404 Not Found")],
    [(1, "429 Too Many Requests")],
    [OTHER, (1, "connection reset")],           # ... on a later page
    [(0, "")],                                  # unreadable
    [(0, "something else")],
    [(0, HEADER)],
    [(0, "Warning: outdated\r\nNot found\r\n")],
    [(0, TOKEN + "Not found\r\n")],             # empty page that claims there is more
    [(0, HEADER + "af-validation-run\r\n")],    # short row
    [OTHER],                                    # never reaches an empty page
])
def test_anything_but_a_clean_absence_refuses(tmp_path, pages):
    cli = Cli(pages=pages)
    assert submit(tmp_path, cli) == 1
    assert_nothing_started(tmp_path, cli)
    assert len(cli.listed) <= 10


@pytest.mark.parametrize("status", [
    (1, "connection reset"),
    (1, "403 Forbidden"),
    (1, "Cannot access kernel 'me/other' (Permission 'kernels.get' was denied)."),
    (1, "Cannot access kernel 'me/af-validation-run' (Permission 'kernels.update' was denied)."),
    (0, "something new"),
])
def test_other_status_answers_never_consult_the_listing(tmp_path, status):
    cli = Cli(status=status)
    assert submit(tmp_path, cli) == 1 and cli.listed == []
    assert_nothing_started(tmp_path, cli)


def test_recorded_run_is_not_replaced(tmp_path):
    """A submitted record is checked with the plain status call: the listing cannot override it."""
    record = tmp_path / "state" / "validation.json"
    record.parent.mkdir()
    record.write_text(json.dumps({"state": "submitted", "run_id": "r1"}))
    cli = Cli()
    assert submit(tmp_path, cli) == 1 and cli.calls == [["kernels", "status"]]
    assert json.loads(record.read_text()) == {"state": "submitted", "run_id": "r1"}


def test_absence_does_not_replace_the_approval(tmp_path):
    cli = Cli()
    with pytest.raises(TellPaintError):
        KaggleProvider(cfg(tmp_path), runner=cli).submit_validation("r1", 600)
    assert [a[0] for a in cli.calls] == ["kernels", "kernels"]   # status, list: nothing uploaded


class Taken(Cli):
    """The job dataset already exists: CLI 2.2.5 says so and exits 0."""

    def __init__(self, version_says="Dataset version is being created."):
        super().__init__()
        self.version_says = version_says

    def __call__(self, args):
        res = super().__call__(args)
        said = {"create": 'Dataset creation error: The requested slug "af-validation" is already in use by a dataset.',
                "version": self.version_says}.get(args[1]) if args[0] == "datasets" else None
        return subprocess.CompletedProcess(args, 0, said, "") if said else res


def test_existing_dataset_gets_a_new_version_before_the_push(tmp_path):
    cli = Taken()
    assert submit(tmp_path, cli) == 0
    order = [" ".join(a) for a in cli.calls]
    assert order.index("datasets create") < order.index("datasets version") < order.index("kernels push")
    assert cli.meta["id"] not in cli.meta["dataset_sources"]   # kernel and job dataset have different names


def test_refused_new_version_starts_no_run(tmp_path):
    cli = Taken("Dataset version creation error: denied")
    assert submit(tmp_path, cli) == 1 and ["kernels", "push"] not in cli.calls
    assert not (tmp_path / "state" / "validation.json").exists()
