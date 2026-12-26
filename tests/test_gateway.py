import json
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

from gateway import server, worker


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def test_reject_bad_route(self):
        for packet in [
            b"all\tunknown\t\t0\n",
            b"exec\tlocal\t\t0\n",
            b"read\tlocal\tid\t-1\n",
        ]:
            with self.assertRaises(ValueError):
                await server.dispatch(packet)

    async def test_ssh_access(self):
        auth = server.Server()
        self.assertFalse(auth.public_key_auth_supported())
        self.assertFalse(auth.connection_requested("localhost", 22, "localhost", 22))
        self.assertFalse(auth.server_requested("localhost", 22))
        self.assertFalse(auth.validate_password("root", "test"))

    async def test_routing(self):
        for machine in server.HOSTS:
            for op in ("start", "send"):
                with patch.object(server, "ask", return_value=["xyz"]) as ask:
                    packet = (
                        op + "\t" + machine + "\tid\t0\nTest message\nline 2"
                    ).encode()
                    self.assertEqual(await server.dispatch(packet), ["xyz"])
                    ask.assert_awaited_once_with(
                        machine, op, "id", 0, "Test message\nline 2"
                    )


class Worker(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
        create table projection_projects(project_id,title,archived_at,deleted_at);
        create table orchestration_v2_projection_threads(thread_id,project_id,title,updated_at,payload_json,archived_at,deleted_at);
        create table orchestration_v2_projection_runs(thread_id,ordinal,status);
        create table orchestration_v2_projection_runtime_requests(thread_id,kind,status);
        create table orchestration_v2_projection_messages(thread_id,role,payload_json,created_at);
        insert into projection_projects values ('project','Project',null,null);
        """)
        for i in range(39):
            info = {"settledAt": "2026-12-23"} if i == 3 else {}
            if i == 4:
                info = {"lineage": {"relationshipToParent": "subagent"}}
            self.db.execute(
                "insert into orchestration_v2_projection_threads values (?,'project','Title',?,?,null,null)",
                (str(i), "2026-12-25T10:%02d" % i, json.dumps(info)),
            )
            self.db.execute(
                "insert into orchestration_v2_projection_runs values (?,1,?)",
                (str(i), "running" if i == 2 else "completed"),
            )
        self.db.execute(
            "insert into orchestration_v2_projection_runtime_requests values ('1','user_input','pending')"
        )
        for i in range(12):
            self.db.execute(
                "insert into orchestration_v2_projection_messages values ('2','assistant',?,?)",
                (json.dumps({"text": str(i)}), "2026-12-25T10:%02d" % i),
            )
        self.db.commit()

    def run_op(self, *args):
        try:
            return worker.request(self.db, *args)
        finally:
            self.db.rollback()

    def test_lists(self):
        self.assertEqual(self.run_op("projects")[0][-1], "38 threads")
        for name, expected in [("waiting", "1"), ("settled", "3"), ("busy", "2")]:
            self.assertEqual([r[0] for r in self.run_op(name)[:-1]], [expected])
        for name, n in [("all", 38), ("active", 37), ("finished", 35)]:
            page1 = self.run_op(name, "project")
            self.assertEqual(page1[-1][-1], "1")
            self.assertEqual(len(page1[:-1] + self.run_op(name, "project", 1)[:-1]), n)
        self.assertEqual(self.run_op("read", "2")[-2][-1], "11")
        self.assertEqual(self.run_op("read", "2", 1)[1][-1], "0")

    @patch.object(subprocess, "run")
    def test_cli(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, '{"threadId":"new"}')
        prompt = "--option\n$(ignore)\tUnicode café"
        for action, i in [("start", "project"), ("send", "2")]:
            result = self.run_op(action, i, 0, prompt)
            self.assertEqual(result, ["new" if action == "start" else "2"])
            self.assertEqual(
                run.call_args.args[0][1:6], ["thread", action, i, "-", "--json"]
            )
            self.assertEqual(run.call_args.kwargs["input"], prompt)
            self.assertNotIn("shell", run.call_args.kwargs)
        with self.assertRaises(ValueError):
            self.run_op("send", "4", 0, prompt)
        with self.assertRaises(ValueError):
            self.run_op("start", "/tmp", 0, prompt)
        self.assertEqual(run.call_count, 2)
        run.return_value = subprocess.CompletedProcess([], 1)
        with self.assertRaises(ValueError):
            self.run_op("send", "2", 0, prompt)
        self.assertEqual(run.call_count, 3)
