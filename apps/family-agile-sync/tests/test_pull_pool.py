"""pull-completions: Pool first-wins + loser cleanup, and the Personal path.

The three repo loaders and both API clients are replaced with fakes, so this
drives the job's real branching without any network.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from family_agile_sync import schema as s
from family_agile_sync.config import Config
from family_agile_sync.jobs import pull_completions as job
from family_agile_sync.repo import AgendaRow, Member, Routine, Tarea
from family_agile_sync.rules import Difficulty, Kind

TODAY = date(2026, 8, 24)


def _config():
    return Config(
        notion_token="t", db_miembros="m", db_rutinas="r", db_agenda="a",
        db_tareas="ta", db_corte="c", anchor_friday=date(2026, 8, 28),
        habitica_client="x", request_delay_seconds=0, dry_run=False,
        force_close=False,
    )


def _member(pid, rate=10):
    return Member(page_id=pid, name=pid.upper(), habitica_user_id=None,
                  colones_por_punto=rate, active=True)


def _routine(pid="R", *, modalidad, kind, mirror, difficulty=Difficulty.INTERMEDIA,
             members=(), elegibles=()):
    return Routine(
        page_id=pid, name=f"routine {pid}", member_ids=list(members),
        elegibles_ids=list(elegibles), kind=kind, modalidad=modalidad, paga=True,
        difficulty=difficulty, recurrencia="Semanal", dias=["L"],
        habitica_task_ids=dict(mirror), habitica_tipo="daily", retired=False,
    )


def _row(pid="a1", *, members, rutina, estado=s.ESTADO_PENDIENTE):
    return AgendaRow(
        page_id=pid, title=pid, member_ids=list(members), rutina_ids=[rutina],
        tarea_ids=[], estado=estado, day=TODAY, origen=None,
        points_applied=None, adjusted=False,
    )


def _tarea(pid="t1", *, member, habitica_task_id, difficulty=Difficulty.INTERMEDIA,
           estado=None, aprobada=True, economia=True):
    return Tarea(
        page_id=pid, title=pid, member_id=member, difficulty=difficulty,
        aprobada=aprobada, habitica_task_id=habitica_task_id, estado=estado,
        economia=economia,
    )


class FakeNotion:
    def __init__(self):
        self.updates = []
        self.created = []

    def update_page(self, page_id, props):
        self.updates.append((page_id, props))

    def create_page(self, database_id, props):
        self.created.append((database_id, props))


#: Cron already ran this morning, so ticked Dailies are today's.
CRON_RAN_TODAY = {
    "needsCron": False,
    "lastCron": "2026-08-24T12:00:00Z",  # 06:00 in Costa Rica
    "preferences": {"dayStart": 0, "timezoneOffset": 360},
}
#: The child has not opened Habitica since Saturday.
CRON_PENDING = {
    "lastCron": "2026-08-22T13:00:00Z",
    "preferences": {"dayStart": 0, "timezoneOffset": 360},
}
NOW = datetime(2026, 8, 24, 9, 0, tzinfo=ZoneInfo("America/Costa_Rica"))


class FakeHabitica:
    def __init__(self, completed, cron=CRON_RAN_TODAY, types=None):
        self._completed = completed
        self._cron = cron
        self._types = types or {}
        self.deleted = []
        self.cron_reads = 0

    def list_tasks(self, task_type=None):
        return [
            {"id": tid, "completed": True, "type": self._types.get(tid, "daily")}
            for tid in self._completed
        ]

    def cron_state(self):
        self.cron_reads += 1
        return self._cron

    def delete_task(self, task_id):
        self.deleted.append(task_id)


@pytest.fixture
def wired(monkeypatch):
    """Returns a helper that installs fakes for a given scenario and runs the job."""
    state = {}

    def go(members, routines, rows, completed_by_member, tareas=(), cron=None, types=None):
        notion = FakeNotion()
        habiticas = {
            name: FakeHabitica(
                completed_by_member.get(name, []),
                cron=(cron or {}).get(name, CRON_RAN_TODAY),
                types=types,
            )
            for name in {m.name for m in members}
        }

        monkeypatch.setattr(job, "load_members", lambda *_: list(members))
        monkeypatch.setattr(job, "load_routines", lambda *_: {r.page_id: r for r in routines})
        monkeypatch.setattr(job, "load_tareas", lambda *_: {t.page_id: t for t in tareas})
        monkeypatch.setattr(job, "load_agenda", lambda *a, **k: list(rows))
        monkeypatch.setattr(job.n, "NotionClient", lambda *_a, **_k: notion)
        monkeypatch.setattr(job, "habitica_credentials", lambda name: (name, "key"))
        monkeypatch.setattr(job, "HabiticaClient",
                            lambda user, key, *a, **k: habiticas[user])

        result = job.run(_config(), today=TODAY, now=NOW)
        state.update(notion=notion, habiticas=habiticas, result=result)
        return state

    return go


def test_pool_first_completer_wins_and_losers_mirror_is_deleted(wired):
    m1, m2 = _member("m1"), _member("m2")
    r = _routine(modalidad=s.MODALIDAD_POOL, kind=Kind.OPCIONAL,
                 elegibles=("m1", "m2"), mirror={"m1": "h1", "m2": "h2"})
    row = _row(members=[], rutina="R")  # unclaimed pool occurrence

    st = wired([m1, m2], [r], [row], {"M1": ["h1"], "M2": ["h2"]})

    assert st["result"] == 1
    assert len(st["notion"].updates) == 1
    page_id, props = st["notion"].updates[0]
    assert page_id == "a1"
    assert props[s.Agenda.ESTADO] == {"status": {"name": s.ESTADO_HECHA}}
    assert props[s.Agenda.MIEMBRO] == {"relation": [{"id": "m1"}]}
    assert props[s.Agenda.PUNTOS_APLICADOS] == {"number": 10}
    assert props[s.Agenda.COLONES] == {"number": 100}
    # m1 won: m2's mirror is removed, m1's is left alone.
    assert st["habiticas"]["M2"].deleted == ["h2"]
    assert st["habiticas"]["M1"].deleted == []


def test_pool_second_completer_in_same_run_is_not_credited(wired):
    m1, m2 = _member("m1"), _member("m2")
    r = _routine(modalidad=s.MODALIDAD_POOL, kind=Kind.OPCIONAL,
                 elegibles=("m1", "m2"), mirror={"m1": "h1", "m2": "h2"})
    st = wired([m1, m2], [r], [_row(members=[], rutina="R")],
              {"M1": ["h1"], "M2": ["h2"]})
    # Exactly one credit even though both ticked their mirror.
    assert st["result"] == 1
    assert len(st["notion"].updates) == 1


def test_personal_completion_is_recorded_without_claiming_membership(wired):
    m1 = _member("m1")
    r = _routine(modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                 members=("m1",), mirror={"m1": "hp"}, difficulty=Difficulty.FACIL)
    st = wired([m1], [r], [_row(members=["m1"], rutina="R")], {"M1": ["hp"]})

    assert st["result"] == 1
    _, props = st["notion"].updates[0]
    # Mandatory completion pays the small acknowledgement (Fácil -> 1 point,
    # 10 colones at this member's rate).
    assert props[s.Agenda.PUNTOS_APLICADOS] == {"number": 1}
    assert props[s.Agenda.COLONES] == {"number": 10}
    assert s.Agenda.MIEMBRO not in props  # personal rows already have their member


def test_nothing_completed_writes_nothing(wired):
    m1 = _member("m1")
    r = _routine(modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                 members=("m1",), mirror={"m1": "hp"})
    st = wired([m1], [r], [_row(members=["m1"], rutina="R")], {"M1": []})
    assert st["result"] == 0
    assert st["notion"].updates == []


# --- Tareas: the Agenda row doesn't pre-exist, it's created on completion --


def test_tarea_completion_creates_agenda_row_and_marks_tarea_hecha(wired):
    m1 = _member("m1")
    t = _tarea(member="m1", habitica_task_id="td1", difficulty=Difficulty.INTERMEDIA)
    st = wired([m1], [], [], {"M1": ["td1"]}, tareas=[t])

    assert st["result"] == 1
    assert len(st["notion"].created) == 1
    db_id, props = st["notion"].created[0]
    assert db_id == "a"
    assert props[s.Agenda.TAREA] == {"relation": [{"id": "t1"}]}
    assert props[s.Agenda.MIEMBRO] == {"relation": [{"id": "m1"}]}
    assert props[s.Agenda.PUNTOS_APLICADOS] == {"number": 10}
    assert props[s.Agenda.COLONES] == {"number": 100}
    assert st["notion"].updates == [
        ("t1", {s.Tareas.ESTADO: {"select": {"name": s.ESTADO_HECHA}}})
    ]


def test_tarea_already_hecha_is_not_recredited(wired):
    m1 = _member("m1")
    t = _tarea(member="m1", habitica_task_id="td1", estado=s.ESTADO_HECHA)
    st = wired([m1], [], [], {"M1": ["td1"]}, tareas=[t])
    assert st["result"] == 0
    assert st["notion"].created == []


def test_tarea_outside_the_economy_is_not_credited(wired):
    m1 = _member("m1")
    t = _tarea(member="m1", habitica_task_id="td1", economia=False)
    st = wired([m1], [], [], {"M1": ["td1"]}, tareas=[t])
    assert st["result"] == 0
    assert st["notion"].created == []
    assert st["notion"].updates == []


def test_tarea_for_a_different_member_is_not_credited(wired):
    m1, m2 = _member("m1"), _member("m2")
    t = _tarea(member="m2", habitica_task_id="td1")
    st = wired([m1, m2], [], [], {"M1": ["td1"], "M2": []}, tareas=[t])
    assert st["result"] == 0
    assert st["notion"].created == []


# --- Stale Daily checkmarks: cron has not run since an earlier day --------


def test_daily_ticked_before_todays_cron_is_not_credited(wired):
    # The child last opened Habitica on Saturday; Monday's box still reads
    # completed from then. Nothing happened today, so nothing is written.
    m1 = _member("m1")
    r = _routine(modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                 members=("m1",), mirror={"m1": "hp"})
    st = wired([m1], [r], [_row(members=["m1"], rutina="R")], {"M1": ["hp"]},
               cron={"M1": CRON_PENDING})

    assert st["result"] == 0
    assert st["notion"].updates == []


def test_needs_cron_flag_also_blocks_daily_credit(wired):
    m1 = _member("m1")
    r = _routine(modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                 members=("m1",), mirror={"m1": "hp"})
    st = wired([m1], [r], [_row(members=["m1"], rutina="R")], {"M1": ["hp"]},
               cron={"M1": {**CRON_RAN_TODAY, "needsCron": True}})
    assert st["result"] == 0


def test_stale_cron_does_not_let_a_pool_row_be_claimed(wired):
    m1 = _member("m1")
    r = _routine(modalidad=s.MODALIDAD_POOL, kind=Kind.OPCIONAL,
                 elegibles=("m1",), mirror={"m1": "h1"})
    st = wired([m1], [r], [_row(members=[], rutina="R")], {"M1": ["h1"]},
               cron={"M1": CRON_PENDING})
    assert st["result"] == 0
    assert st["habiticas"]["M1"].deleted == []


def test_stale_cron_still_credits_a_ticked_todo(wired):
    # To-Dos keep their completed flag across cron on purpose, so a pending
    # cron says nothing about them.
    m1 = _member("m1")
    t = _tarea(member="m1", habitica_task_id="td1")
    st = wired([m1], [], [], {"M1": ["td1"]}, tareas=[t],
               cron={"M1": CRON_PENDING}, types={"td1": "todo"})
    assert st["result"] == 1
    assert st["habiticas"]["M1"].cron_reads == 0  # no Daily ticked: no extra call


def test_one_stale_account_does_not_block_another(wired):
    m1, m2 = _member("m1"), _member("m2")
    r1 = _routine("R1", modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                  members=("m1",), mirror={"m1": "h1"})
    r2 = _routine("R2", modalidad=s.MODALIDAD_PERSONAL, kind=Kind.MANDATORY,
                  members=("m2",), mirror={"m2": "h2"})
    rows = [_row("a1", members=["m1"], rutina="R1"),
            _row("a2", members=["m2"], rutina="R2")]
    st = wired([m1, m2], [r1, r2], rows, {"M1": ["h1"], "M2": ["h2"]},
               cron={"M1": CRON_PENDING})
    assert st["result"] == 1
    assert [page_id for page_id, _ in st["notion"].updates] == ["a2"]
